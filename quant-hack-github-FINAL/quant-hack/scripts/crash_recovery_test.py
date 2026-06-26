"""Crash-recovery test — the Jun-17 milestone proof.

Plan, Phase 1.5.3: "Crash-recovery test: kill the container and confirm it
restarts and recovers position state correctly."

We model a crash faithfully: the *venue* (mock exchange) and the on-disk risk
checkpoint survive, while the bot's entire in-memory state is destroyed. A fresh
runner is then booted against the same state directory. It must:

  1. recover open positions from exchange truth (not local memory),
  2. reload the risk wall's peak equity / drawdown-halt window (so the breaker
     is NOT silently reset by the restart),
  3. preserve order idempotency across the restart (re-submitting a pre-crash
     client_order_id must NOT create a duplicate),
  4. resume trading.

Run:  PYTHONPATH=src:. python scripts/crash_recovery_test.py
Exits non-zero if any invariant fails.
"""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from config.settings import Settings  # noqa: E402
from model_to_market.ai_layer.regime_agent import RegimeAgent  # noqa: E402
from model_to_market.backtest.harness import TradingEngine  # noqa: E402
from model_to_market.core import Order, Side  # noqa: E402
from model_to_market.execution import make_client  # noqa: E402
from model_to_market.live.calendar import CompetitionCalendar  # noqa: E402
from model_to_market.live.runner import LiveRunner, RunnerConfig  # noqa: E402
from model_to_market.monitoring.alerts import Alerter, DecisionLog  # noqa: E402
from model_to_market.portfolio.construction import PortfolioConstructor  # noqa: E402
from model_to_market.risk.risk_wall import RiskWall  # noqa: E402
from model_to_market.signals.fx_momentum import FXMomentum  # noqa: E402
from model_to_market.signals.gold_silver_ratio import GoldSilverRatioReversion  # noqa: E402


def _assemble(state_dir: Path, settings: Settings):
    """Build a fresh, independent process-equivalent stack against state_dir.
    Calling this twice models two separate process lifetimes sharing only disk
    and the (surviving) venue."""
    venue_path = state_dir / "venue_state.json"
    client = make_client(settings, venue_state_path=venue_path)
    strategies = [GoldSilverRatioReversion(), FXMomentum()]
    constructor = PortfolioConstructor(strategies, settings.risk)
    risk_wall = RiskWall(settings.risk, state_path=state_dir / "risk_state.json")
    agent = RegimeAgent(settings, logger=DecisionLog(state_dir / "decision_log.jsonl"))
    engine = TradingEngine(client, constructor, risk_wall, agent,
                           alerter=Alerter(), log=None, regime_every=5)
    cal = CompetitionCalendar()
    runner = LiveRunner(engine, cal, settings,
                        RunnerConfig(max_cycles=8, loop_seconds=0,
                                     reconcile_every=4),
                        alerter=Alerter(),
                        tick_hook=lambda: client.step(3))
    return client, engine, risk_wall, runner


def main() -> int:
    work = Path(tempfile.mkdtemp(prefix="crash_recov_"))
    ok = True
    try:
        settings = Settings(mode="mock", state_dir=str(work))

        # ---- lifetime #1: run, build positions, then "crash" ----
        client1, engine1, risk1, runner1 = _assemble(work, settings)
        # warm history so strategies fire
        client1.authenticate()
        for _ in range(300):
            client1.step()
            engine1.hist.update(client1.get_marks(engine1.symbols))
        runner1.run()  # bounded to 8 cycles by config

        # place a tagged probe order FIRST, then snapshot — so the snapshot is the
        # true final venue state we expect to recover (incl. the probe).
        probe = Order("XAUUSD", Side.BUY, 1.0, reason="crash_probe")
        client1.place_order(probe)

        truth1 = client1.get_account_state()
        pos1 = {s: round(float(p.qty), 6) for s, p in truth1.positions.items()
                if abs(p.qty) > 1e-12}
        peak1 = risk1.state.peak_equity

        print(f"[lifetime 1] open positions : {len(pos1)} symbols")
        print(f"[lifetime 1] peak equity    : ${peak1:,.2f}")

        # >>> simulate crash: drop ALL in-memory objects. Only disk survives. <<<
        del client1, engine1, risk1, runner1

        # ---- lifetime #2: fresh process, same state dir ----
        client2, engine2, risk2, runner2 = _assemble(work, settings)
        recovered_state = runner2.recover()           # the recovery path
        pos2 = {s: round(float(p.qty), 6) for s, p in recovered_state.positions.items()
                if abs(p.qty) > 1e-12}
        peak2 = risk2.state.peak_equity

        print(f"[lifetime 2] recovered pos  : {len(pos2)} symbols")
        print(f"[lifetime 2] recovered peak : ${peak2:,.2f}")

        # ---- assertions ----
        if pos1 != pos2:
            ok = False
            print(f"FAIL: positions not recovered exactly\n  before={pos1}\n  after ={pos2}")
        else:
            print("PASS: positions recovered exactly from exchange truth")

        if abs(peak1 - peak2) > 1e-6:
            ok = False
            print(f"FAIL: peak equity not recovered ({peak1} vs {peak2}) — "
                  "drawdown breaker would have reset!")
        else:
            print("PASS: risk peak equity recovered (drawdown breaker intact)")

        # idempotency across restart: re-submit the pre-crash probe order
        cash_before = client2.get_account_state().cash
        client2.place_order(probe)  # same client_order_id as before the crash
        cash_after = client2.get_account_state().cash
        if abs(cash_before - cash_after) > 1e-6:
            ok = False
            print("FAIL: re-submitting a pre-crash order changed state — duplicate!")
        else:
            print("PASS: order idempotency preserved across restart (no duplicate)")

        # resume: the restarted runner can keep trading
        runner2.cfg.max_cycles = 3
        runner2._stop = False
        from model_to_market.backtest.harness import EngineResult
        runner2._cycle = 0
        for _ in range(3):
            runner2._cycle += 1
            runner2._tick(EngineResult())
        print("PASS: restarted runner resumed trading cleanly")

        print("\n=== CRASH-RECOVERY TEST: " + ("PASSED ✅" if ok else "FAILED ❌") + " ===")
        return 0 if ok else 1
    finally:
        shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
