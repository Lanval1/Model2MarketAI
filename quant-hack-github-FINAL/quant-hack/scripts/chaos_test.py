"""Phase 3 — Lock-Down Hardening: the chaos test checklist.

Break our own system on purpose before the market can. Each check injects a
failure and asserts the required behaviour from the plan's chaos-test table.
Exits non-zero if any check fails — the gate that must be green before the
strategy lock (Jun 21, 22:00).

    PYTHONPATH=src:. python scripts/chaos_test.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from config.settings import RiskLimits, Settings  # noqa: E402
from model_to_market.ai_layer.regime_agent import RegimeAgent  # noqa: E402
from model_to_market.backtest.harness import EngineResult, TradingEngine  # noqa: E402
from model_to_market.core import Order, OrderType, Side  # noqa: E402
from model_to_market.execution.mock import MockExchangeClient  # noqa: E402
from model_to_market.execution.syphonix import with_backoff  # noqa: E402
from model_to_market.live.calendar import BST, CompetitionCalendar, Milestones  # noqa: E402
from model_to_market.live.runner import LiveRunner, RunnerConfig  # noqa: E402
from model_to_market.monitoring.alerts import Alerter  # noqa: E402
from model_to_market.portfolio.construction import PortfolioConstructor  # noqa: E402
from model_to_market.risk.risk_wall import RejectReason, RiskWall  # noqa: E402
from model_to_market.signals.gold_silver_ratio import GoldSilverRatioReversion  # noqa: E402
from model_to_market.signals.history import PriceHistory  # noqa: E402
from datetime import datetime  # noqa: E402

CHECKS = []


def check(name):
    def deco(fn):
        CHECKS.append((name, fn))
        return fn
    return deco


# 1 ---------------------------------------------------------------
@check("network drop mid-order: retry + idempotency, no duplicate/lost order")
def network_drop():
    # (a) transient failures are retried with backoff
    calls = {"n": 0}
    def flaky():
        calls["n"] += 1
        if calls["n"] < 3:
            raise ConnectionError("network blip")
        return "ok"
    assert with_backoff(flaky, base=0.0) == "ok" and calls["n"] == 3
    # (b) the ambiguous "did my order land?" case: re-sending the same
    #     client_order_id after a drop must NOT create a second order
    c = MockExchangeClient(); c.authenticate()
    o = Order("XAUUSD", Side.BUY, 1.0)
    f1 = c.place_order(o)
    f2 = c.place_order(o)           # retry after uncertain ack
    assert f1.order_id == f2.order_id
    assert abs(c.get_account_state().positions["XAUUSD"].qty - 1.0) < 1e-9
    return "retried 3x; re-send idempotent; position = 1.0 (no duplicate)"


# 2 ---------------------------------------------------------------
@check("garbage / NaN price data: rejected, no trade fires on bad input")
def nan_data():
    wall = RiskWall(RiskLimits())
    from model_to_market.core import AccountState
    acct = AccountState(cash=1_000_000)
    d_qty = wall.check(Order("EURUSD", Side.BUY, float("nan")), acct, {"EURUSD": 1.1})
    d_mark = wall.check(Order("EURUSD", Side.BUY, 1000), acct, {"EURUSD": float("nan")})
    assert not d_qty.approved and d_qty.reason == RejectReason.BAD_INPUT
    assert not d_mark.approved and d_mark.reason == RejectReason.BAD_INPUT
    # PriceHistory silently drops NaN / non-positive ticks
    h = PriceHistory(); h.update({"EURUSD": float("nan")}); h.update({"EURUSD": -1.0})
    assert h.series("EURUSD").size == 0
    return "NaN qty & NaN mark rejected (BAD_INPUT); NaN ticks dropped from history"


# 3 ---------------------------------------------------------------
@check("exchange API down for an hour: waits, retries, alerts, no crash/spiral")
def api_down():
    class DeadClient(MockExchangeClient):
        def get_account_state(self):
            raise ConnectionError("venue 503")
    s = Settings(mode="mock")
    client = DeadClient(); client.authenticate()
    engine = _engine(client, s)
    runner = LiveRunner(engine, CompetitionCalendar(), s,
                        RunnerConfig(max_cycles=1, loop_seconds=0), alerter=_QuietAlerter())
    # reconcile must catch the venue error and alert, not crash or spin
    runner._reconcile()
    assert runner.alerter.warnings, "expected a warning alert on venue down"
    # backoff gives up after finite retries instead of looping forever
    raised = False
    try:
        with_backoff(lambda: (_ for _ in ()).throw(ConnectionError("down")),
                     retries=3, base=0.0)
    except ConnectionError:
        raised = True
    assert raised
    return "venue error caught + alerted; backoff exhausts cleanly (no infinite spiral)"


# 4 ---------------------------------------------------------------
@check("Claude API call fails: conservative fallback verdict")
def claude_fail():
    s = Settings(mode="mock", anthropic_api_key="sk-fake")
    agent = RegimeAgent(s)
    class Boom:
        class messages:
            @staticmethod
            def create(**_):
                raise RuntimeError("api error")
    agent._client = Boom()
    hist = PriceHistory()
    for _ in range(50):
        hist.update({"BTCUSD": 68000.0, "ETHUSD": 3600.0})
    v = agent.assess(hist, ["BTCUSD", "ETHUSD"])
    assert v.confidence == 0.0 and v.crypto_mult <= 0.5  # conservative default
    return f"fallback verdict: regime={v.regime.value} crypto_mult={v.crypto_mult}"


# 5 ---------------------------------------------------------------
@check("drawdown limit breached: flatten, halt, alert, resume after cooldown")
def drawdown_breaker():
    box = [0.0]
    wall = RiskWall(RiskLimits(daily_drawdown_halt=0.10, cooldown_minutes=45),
                    clock=lambda: box[0])
    wall.update_equity(1_000_000)
    tripped = wall.update_equity(880_000)        # -12% > 10% halt
    assert tripped and wall.is_halted()
    from model_to_market.core import AccountState, Position
    acct = AccountState(cash=0, positions={"BTCUSD": Position("BTCUSD", 2.0, 68000)})
    flat = wall.flatten_orders(acct)
    assert flat and flat[0].side == Side.SELL
    box[0] += 46 * 60                            # past cooldown
    assert not wall.is_halted()
    return "halted on -12% DD; flatten order generated; auto-resumed after cooldown"


# 6 ---------------------------------------------------------------
@check("Jun 26 close: pre-wired liquidation flattens all positions cleanly")
def eoc_liquidation():
    s = Settings(mode="mock")
    client = MockExchangeClient(); client.authenticate()
    # open some positions
    for sym, q in [("XAUUSD", 2.0), ("BTCUSD", 1.0), ("EURUSD", 50_000)]:
        client.place_order(Order(sym, Side.BUY, q))
    engine = _engine(client, s)
    # calendar pinned to just after the close
    past = Milestones()
    cal = CompetitionCalendar(past, clock=lambda: datetime(2026, 6, 26, 22, 1, tzinfo=BST))
    runner = LiveRunner(engine, cal, s, RunnerConfig(max_cycles=1, loop_seconds=0),
                        alerter=_QuietAlerter())
    runner._liquidate("competition_close")
    open_pos = [p for p in client.get_account_state().positions.values() if abs(p.qty) > 1e-9]
    assert not open_pos, f"positions left open: {open_pos}"
    return "all positions flattened at the close (clean exit)"


# 7 ---------------------------------------------------------------
@check("crash & restart: position + risk state recovered (idempotency intact)")
def crash_restart(tmp=Path("/tmp/chaos_state")):
    import shutil
    shutil.rmtree(tmp, ignore_errors=True); tmp.mkdir(parents=True)
    venue = tmp / "venue.json"
    c1 = MockExchangeClient(state_path=venue); c1.authenticate()
    c1.place_order(Order("XAUUSD", Side.BUY, 3.0))
    wall1 = RiskWall(RiskLimits(), state_path=tmp / "risk.json")
    wall1.update_equity(1_000_000); wall1.update_equity(1_050_000); wall1.save_state()
    del c1, wall1
    # restart: new objects, same disk + surviving venue
    c2 = MockExchangeClient(state_path=venue); c2.authenticate()
    wall2 = RiskWall(RiskLimits(), state_path=tmp / "risk.json")
    assert abs(c2.get_account_state().positions["XAUUSD"].qty - 3.0) < 1e-9
    assert abs(wall2.state.peak_equity - 1_050_000) < 1e-6
    shutil.rmtree(tmp, ignore_errors=True)
    return "positions from venue truth + peak equity from checkpoint recovered"


# --- helpers -------------------------------------------------------------
class _QuietAlerter(Alerter):
    def __init__(self):
        super().__init__()
        self.warnings = []
    def alert(self, level, msg):
        if level in ("warning", "critical"):
            self.warnings.append(msg)


def _engine(client, s):
    constructor = PortfolioConstructor([GoldSilverRatioReversion()], s.risk)
    wall = RiskWall(s.risk)
    return TradingEngine(client, constructor, wall, agent=None, alerter=_QuietAlerter())


def main() -> int:
    print(f"\n{'='*72}\nPHASE 3 — CHAOS TEST CHECKLIST (break it before the market does)\n{'='*72}")
    passed = 0
    for name, fn in CHECKS:
        try:
            detail = fn()
            print(f"  ✅ {name}\n       {detail}")
            passed += 1
        except Exception as exc:
            print(f"  ❌ {name}\n       FAILED: {type(exc).__name__}: {exc}")
    ok = passed == len(CHECKS)
    print(f"\n{'='*72}\nCHAOS SUITE: {passed}/{len(CHECKS)} "
          + ("PASSED ✅ — safe to lock" if ok else "FAILED ❌ — DO NOT LOCK") + f"\n{'='*72}\n")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
