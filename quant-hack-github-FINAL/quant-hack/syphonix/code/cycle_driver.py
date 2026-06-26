"""Syphonix cycle driver — the compliant accelerator (Option 3).

You stay the trigger (the human executes in the chats — fully within the rules).
This tool removes the busywork around that:

  * pulls live prices into the engine and computes the market / signals / sizing
  * runs the REAL risk wall (preflight) to pre-compute the Guardian's ground truth
  * pre-fills all four chat prompts with the numbers (no placeholders to edit)
  * validates every reply you paste back against its schema
  * cross-checks the Risk chat's approved sizes against the code and FLAGS any
    divergence (a hallucinating agent gets caught before execution)
  * logs the full cycle for the pitch

It NEVER places an order and NEVER touches the platform — it prepares and checks.
This keeps you inside the competition rules (no API automation, no chat scripting).

USAGE
  # interactive (you paste each chat reply, end each with a line: END)
  PYTHONPATH=src:. python syphonix/code/cycle_driver.py --equity 1020000

  # demo / self-test (canned replies, no typing)
  PYTHONPATH=src:. python syphonix/code/cycle_driver.py --demo

  # live prices: provide a JSON file {"BTCUSD":[...], ...} of recent bars per symbol
  PYTHONPATH=src:. python syphonix/code/cycle_driver.py --prices prices.json --equity 1020000
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "syphonix" / "code"))

from config.settings import get_settings  # noqa: E402
from model_to_market.core import (AccountState, AssetClass, UNIVERSE,  # noqa: E402
                                  asset_class_of)
from model_to_market.portfolio.construction import PortfolioConstructor  # noqa: E402
from model_to_market.signals.crypto_relval import CryptoRelativeValue  # noqa: E402
from model_to_market.signals.fx_momentum import FXMomentum  # noqa: E402
from model_to_market.signals.gold_silver_ratio import GoldSilverRatioReversion  # noqa: E402
from model_to_market.signals.history import PriceHistory  # noqa: E402
from model_to_market.ai_layer.regime_agent import extract_features  # noqa: E402
import schemas  # noqa: E402  (syphonix/code/schemas.py)
import preflight as pf  # noqa: E402

STOPS = {AssetClass.FX: 0.4, AssetClass.GOLD: 0.8, AssetClass.SILVER: 1.2, AssetClass.CRYPTO: 2.0}
TPS = {AssetClass.FX: 0.8, AssetClass.GOLD: 1.6, AssetClass.SILVER: 2.4, AssetClass.CRYPTO: 3.0}


# ---------- build the data packet from the engine ----------
def build_history(prices_file: str | None, demo: bool) -> tuple[PriceHistory, dict]:
    hist = PriceHistory()
    if prices_file:
        data = json.loads(Path(prices_file).read_text())
        n = min(len(v) for v in data.values())
        for i in range(n):
            hist.update({s: float(data[s][i]) for s in data})
        marks = {s: float(data[s][-1]) for s in data}
    else:  # demo / no live feed yet -> mock
        from model_to_market.execution.mock import MockExchangeClient
        c = MockExchangeClient(seed=11); c.authenticate()
        for _ in range(320):
            c.step(); hist.update(c.get_marks(list(UNIVERSE.keys())))
        marks = c.get_marks(list(UNIVERSE.keys()))
    return hist, marks


def market_block(hist: PriceHistory) -> str:
    syms = list(UNIVERSE.keys())
    f = extract_features(hist, syms)
    lines = [f"crypto_vol_ratio: {f.crypto_vol_ratio:.2f}"]
    if hist.ready("XAUUSD", 240) and hist.ready("XAGUSD", 240):
        g = hist.series("XAUUSD")[-240:]; sv = hist.series("XAGUSD")[-240:]
        n = min(len(g), len(sv)); r = g[-n:] / sv[-n:]
        lines.append(f"gold/silver ratio z-score: {(r[-1]-r.mean())/(r.std() or 1):+.2f}")
    if hist.ready("BTCUSD", 180) and hist.ready("ETHUSD", 180):
        b = np.log(hist.series("BTCUSD")[-180:] / hist.series("BTCUSD")[-180])
        e = np.log(hist.series("ETHUSD")[-180:] / hist.series("ETHUSD")[-180])
        sp = b - e
        lines.append(f"BTC-ETH spread z-score: {(sp[-1]-sp.mean())/(sp.std() or 1):+.2f}")
    lines.append("realised vol by instrument:")
    for ac in (AssetClass.FX, AssetClass.GOLD, AssetClass.SILVER, AssetClass.CRYPTO):
        row = " ".join(f"{s}={hist.realised_vol(s,100):.5f}" for s in syms if asset_class_of(s) == ac)
        lines.append(f"  {ac.value}: {row}")
    return "\n".join(lines)


def signals_block(hist: PriceHistory) -> str:
    out = []
    for strat in (GoldSilverRatioReversion(), FXMomentum(), CryptoRelativeValue()):
        sig = strat.signals(hist)
        out.append(f"  {strat.name}: " + (", ".join(f"{k} {v:+.2f}" for k, v in sig.items())
                   if sig else "(no signal / inside no-trade band)"))
    return "\n".join(out)


def sizing_orders(hist: PriceHistory, equity: float, regime_mult: dict | None,
                  marks: dict) -> list[dict]:
    s = get_settings()
    book = PortfolioConstructor(
        [GoldSilverRatioReversion(), FXMomentum(), CryptoRelativeValue()], s.risk
    ).build(hist, equity, regime_mult)
    orders = []
    for sym, notl in sorted(book.target_notional.items(), key=lambda kv: -abs(kv[1])):
        ac = asset_class_of(sym)
        orders.append({"symbol": sym, "side": "buy" if notl > 0 else "sell",
                       "notional_usd": round(abs(notl)), "stop_pct": STOPS[ac],
                       "take_profit_pct": TPS[ac]})
    return orders


# ---------- reply reading + validation ----------
def read_reply(agent: str, replies_iter=None):
    """Read a JSON reply (interactive: until a line 'END'; demo: from iterator)."""
    if replies_iter is not None:
        raw = next(replies_iter)
    else:
        print(f"\n  ↳ paste the {agent} JSON reply, then a line with just END:")
        buf = []
        for line in sys.stdin:
            if line.strip() == "END":
                break
            buf.append(line)
        raw = "".join(buf)
    try:
        obj = schemas.validate(agent, raw)
        print(f"  ✓ {agent} reply valid")
        return obj
    except Exception as exc:
        print(f"  ✗ {agent} reply INVALID: {exc}")
        return None


# ---------- the cycle ----------
def run_cycle(n: int, hist, marks, equity, peak, replies_iter=None) -> dict:
    s = get_settings()
    log = {"cycle": n, "ts": time.time()}
    print("=" * 74)
    print(f"CYCLE {n}  ·  equity ${equity:,.0f}  ·  driver prepares, YOU execute in the chats")
    print("=" * 74)

    mkt, sig = market_block(hist), signals_block(hist)

    # ---- CHAT 1 prompt ----
    print("\n----- CHAT 1 — MARKET ANALYST (paste this) -----")
    print(f"CYCLE {n}. Market packet:\n{mkt}\nNews/catalysts now: {{fill in or 'none'}}\n"
          "Return the REGIME VERDICT JSON + rationale.")
    c1 = read_reply("market_analyst", replies_iter)
    if not c1:
        return {**log, "status": "abort_chat1"}
    rm = {AssetClass.FX: c1.budget_multiplier.fx, AssetClass.GOLD: c1.budget_multiplier.gold,
          AssetClass.SILVER: c1.budget_multiplier.silver, AssetClass.CRYPTO: c1.budget_multiplier.crypto}
    log["regime"] = c1.regime.value

    # ---- CHAT 2 prompt (Chat 1 reply embedded) ----
    print("\n----- CHAT 2 — STRATEGY ADVISOR (paste this) -----")
    print(f"CYCLE {n}. Regime verdict (Chat 1): {c1.model_dump_json()}\n"
          f"Signals packet:\n{sig}\nReturn the TARGET BOOK JSON. Respect no-trade bands.")
    c2 = read_reply("strategy_advisor", replies_iter)
    if not c2:
        return {**log, "status": "abort_chat2"}

    # ---- compute sizing + preflight (the ground truth) ----
    orders = sizing_orders(hist, equity, rm, marks)
    ground = pf.preflight(orders, marks, AccountState(cash=equity), peak_equity=peak)
    sizing_txt = " · ".join(f"{o['symbol']} {o['side']} ${o['notional_usd']:,}" for o in orders)

    # ---- CHAT 3 prompt (Chat 2 reply + multipliers + sizing + preflight embedded) ----
    print("\n----- CHAT 3 — RISK (paste this) -----")
    print(f"CYCLE {n}. Target book (Chat 2): {c2.model_dump_json()}\n"
          f"Regime budget multipliers (Chat 1): {json.dumps(c1.budget_multiplier.model_dump())}\n"
          f"Suggested sizing: {sizing_txt}\n"
          f"Account: equity ${equity:,.0f}, peak ${peak:,.0f}, leverage 0x, no open positions.\n"
          f"Preflight (deterministic ground truth): leverage {ground['projected_leverage_x']}x, "
          f"margin level {ground['projected_margin_level']}, "
          f"largest-instrument {ground['projected_largest_instrument_frac']:.0%}, "
          f"net-directional {ground['projected_net_directional_frac']:.0%}, "
          f"breaches {ground['concentration_breaches'] or 'none'}.\nSIZE then GUARD. Return the RISK JSON.")
    c3 = read_reply("risk", replies_iter)
    if not c3:
        return {**log, "status": "abort_chat3"}

    # ---- CROSS-CHECK Chat 3 vs the code's ground truth ----
    gt = {r["symbol"]: r["approved_notional_usd"] for r in ground["rulings"]
          if r["decision"] != "reject"}
    divergences = []
    for o in c3.approved():
        g = gt.get(o.symbol, 0.0)
        if g == 0 and o.approved_notional_usd > 0:
            divergences.append(f"{o.symbol}: chat approved ${o.approved_notional_usd:,.0f} but code REJECTS")
        elif g > 0 and abs(o.approved_notional_usd - g) > 0.10 * g + 1:
            divergences.append(f"{o.symbol}: chat ${o.approved_notional_usd:,.0f} vs code ${g:,.0f}")
    if c3.missing_stops():
        divergences.append(f"missing stops on: {', '.join(c3.missing_stops())}")
    if c3.projected_leverage_x > s.risk.hard_max_leverage:
        divergences.append(f"chat leverage {c3.projected_leverage_x}x > hard cap {s.risk.hard_max_leverage}x")

    if divergences:
        print("\n  ⚠ RISK CHAT DIVERGES FROM THE CODE — REVIEW BEFORE EXECUTING:")
        for d in divergences:
            print(f"     • {d}")
        print("  → Recommend executing the CODE's preflight sizes, not the chat's, for the flagged legs.")
    else:
        print("\n  ✓ Risk chat matches the deterministic risk wall — safe to execute.")
    log["divergences"] = divergences

    # ---- CHAT 4 prompt (approved orders embedded) ----
    approved = [{"symbol": o.symbol, "side": o.side,
                 "approved_notional_usd": o.approved_notional_usd,
                 "stop_pct": o.stop_pct, "take_profit_pct": o.take_profit_pct}
                for o in c3.approved()]
    print("\n----- CHAT 4 — TASK EXECUTOR (paste this) -----")
    print(f"CYCLE {n}. Execute the APPROVED orders only:\n{json.dumps(approved)}\n"
          "Place each at the approved notional/side with a fresh client order id, attach the "
          "stop/take-profit, read back the fill. Return the EXECUTION REPORT JSON.")
    c4 = read_reply("task_executor", replies_iter)
    log["status"] = "complete" if c4 else "abort_chat4"
    if c4:
        log["book_reconciled"] = c4.book_reconciled
        print(f"\n  ✓ Cycle {n} complete. Reconciled: {c4.book_reconciled}. "
              f"{'Divergences flagged above.' if divergences else 'No divergences.'}")
    # persist
    logp = ROOT / "data" / "cycle_log.jsonl"
    logp.parent.mkdir(exist_ok=True)
    with logp.open("a") as fh:
        fh.write(json.dumps(log, default=str) + "\n")
    return log


def _demo_replies():
    """Canned, internally-consistent replies for a self-test (no typing)."""
    return iter([
        json.dumps({"regime": "neutral", "confidence": 0.6,
            "volatility_state": {"fx": "normal", "gold": "normal", "silver": "normal", "crypto": "normal"},
            "budget_multiplier": {"fx": 1.0, "gold": 1.0, "silver": 1.0, "crypto": 0.6},
            "catalysts": [], "dollar_correlation_warning": False, "rationale": "calm; crypto 0.6"}),
        json.dumps({"targets": {"AUDUSD": 0.85, "XAUUSD": 0.50, "XAGUSD": -0.50},
            "active_strategies": ["fx_momentum", "gold_silver_ratio"],
            "flat_instruments": ["BTCUSD"], "notes": "long gold/short silver; FX legs"}),
        json.dumps({"orders": [
            {"symbol": "AUDUSD", "side": "buy", "approved_notional_usd": 218792,
             "delta_notional_usd": 218792, "stop_pct": 0.4, "take_profit_pct": 0.8,
             "decision": "approve", "reason": "ok"},
            {"symbol": "XAUUSD", "side": "buy", "approved_notional_usd": 24584,
             "delta_notional_usd": 24584, "stop_pct": 0.8, "take_profit_pct": 1.6,
             "decision": "approve", "reason": "ok"}],
            "halt_active": False, "projected_leverage_x": 1.23, "projected_margin_level": 24.4,
            "projected_largest_instrument_frac": 0.17, "projected_net_directional_frac": 0.0,
            "verdict": "inside caps; approved with stops"}),
        json.dumps({"fills": [{"symbol": "AUDUSD", "side": "buy",
            "requested_notional_usd": 218792, "filled_notional_usd": 218770, "avg_price": 0.6612,
            "slippage_pips": 0.2, "status": "filled", "client_order_id": "c1-audusd-01"}],
            "resulting_positions": {"AUDUSD": 330900.0}, "rejected_or_partial": [],
            "book_reconciled": True, "summary": "filled; reconciled"}),
    ])


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--prices", default=None, help="JSON {symbol:[bars]} of recent live prices")
    ap.add_argument("--equity", type=float, default=1_020_000.0)
    ap.add_argument("--peak", type=float, default=None)
    ap.add_argument("--cycle", type=int, default=1)
    ap.add_argument("--demo", action="store_true", help="run with canned replies (self-test)")
    a = ap.parse_args()

    hist, marks = build_history(a.prices, demo=a.demo or not a.prices)
    peak = a.peak if a.peak is not None else a.equity
    replies = _demo_replies() if a.demo else None
    run_cycle(a.cycle, hist, marks, a.equity, peak, replies_iter=replies)
    print("\n(Driver only prepares and checks. You execute in the Syphonix chats — "
          "no API automation, fully within the rules.)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
