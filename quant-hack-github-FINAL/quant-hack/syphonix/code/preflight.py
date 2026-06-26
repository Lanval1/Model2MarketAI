"""Risk Guardian preflight check.

Runs the REAL risk wall from the codebase against a proposed order set and returns
APPROVE / TRIM(size) / REJECT per order — the deterministic ground truth the Risk
Guardian chat should reproduce. Paste this output into the Guardian chat so its
verdict matches the code exactly.

Order set format (JSON or Python list):
    [{"symbol": "XAUUSD", "side": "sell", "notional_usd": 220000,
      "stop_pct": 0.8}, ...]

    PYTHONPATH=src:. python syphonix/code/preflight.py        # demo
    echo '<json orders>' | PYTHONPATH=src:. python syphonix/code/preflight.py -
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from config.settings import get_settings  # noqa: E402
from model_to_market.core import (AccountState, MAX_LEVERAGE, Order,  # noqa: E402
                                  Position, Side)
from model_to_market.risk.risk_wall import RiskWall  # noqa: E402


def preflight(orders: list[dict], marks: dict[str, float],
              account: AccountState, peak_equity: float | None = None) -> dict:
    s = get_settings()
    wall = RiskWall(s.risk)
    if peak_equity:
        wall.update_equity(peak_equity)
    equity = account.equity(marks)
    wall.update_equity(equity)

    rulings = []
    # apply approved orders to a running account copy so projections compound
    running = AccountState(cash=account.cash,
                           positions={k: Position(v.symbol, v.qty, v.avg_price)
                                      for k, v in account.positions.items()})
    for o in orders:
        sym = o["symbol"]; mark = marks[sym]
        side = Side(o["side"])
        has_stop = float(o.get("stop_pct", 0) or 0) > 0
        notional = float(o["notional_usd"])

        def _decision(notl):
            qty = notl / mark
            order = Order(sym, side, qty)
            return wall.check(order, running, marks)

        if not has_stop:
            rulings.append({"symbol": sym, "decision": "reject",
                            "approved_notional_usd": 0.0, "reason": "no stop/exit attached"})
            continue

        d = _decision(notional)
        if d.approved:
            approved = notional
            decision = "approve"; reason = "ok"
        else:
            # try to trim to the largest notional that passes (binary search)
            lo, hi = 0.0, notional
            for _ in range(18):
                mid = (lo + hi) / 2
                if _decision(mid).approved:
                    lo = mid
                else:
                    hi = mid
            approved = lo
            if approved < notional * 0.02:
                decision = "reject"; reason = d.reason.value
            else:
                decision = "trim"; reason = f"{d.reason.value} (trimmed to fit)"
        rulings.append({"symbol": sym, "decision": decision,
                        "approved_notional_usd": round(approved, 0), "reason": reason})
        # apply the approved portion to the running book
        if approved > 0:
            qty = approved / mark
            pos = running.positions.get(sym, Position(sym))
            pos.qty += qty if side == Side.BUY else -qty
            running.positions[sym] = pos
            running.cash -= (qty * mark) if side == Side.BUY else -(qty * mark)

    gross = running.gross_exposure(marks)
    eq = running.equity(marks) or equity
    return {
        "rulings": rulings,
        "halt_active": wall.is_halted(),
        "projected_leverage_x": round(gross / eq, 2) if eq else None,
        "projected_margin_level": round((eq / (gross / MAX_LEVERAGE)), 1) if gross else None,
        "projected_largest_instrument_frac": round(running.largest_instrument_share(marks), 2),
        "projected_net_directional_frac": round(running.net_directional_exposure(marks), 2),
        "concentration_breaches": wall.concentration_breaches(running, marks),
    }


def _demo():
    from model_to_market.execution.mock import MockExchangeClient
    from model_to_market.core import UNIVERSE
    c = MockExchangeClient(seed=5); c.authenticate()
    for _ in range(5):
        c.step()
    marks = c.get_marks(list(UNIVERSE.keys()))
    account = AccountState(cash=1_000_000.0)
    orders = [
        {"symbol": "XAUUSD", "side": "sell", "notional_usd": 220000, "stop_pct": 0.8},
        {"symbol": "XAGUSD", "side": "buy", "notional_usd": 220000, "stop_pct": 1.2},
        {"symbol": "EURUSD", "side": "buy", "notional_usd": 300000, "stop_pct": 0.4},
        {"symbol": "BTCUSD", "side": "sell", "notional_usd": 600000, "stop_pct": 2.0},  # over crypto budget -> trim
        {"symbol": "SOLUSD", "side": "buy", "notional_usd": 50000},                     # no stop -> reject
    ]
    return preflight(orders, marks, account, peak_equity=1_000_000.0)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "-":
        orders = json.loads(sys.stdin.read())
        from model_to_market.execution.mock import MockExchangeClient
        from model_to_market.core import UNIVERSE
        c = MockExchangeClient(); c.authenticate()
        marks = c.get_marks(list(UNIVERSE.keys()))
        result = preflight(orders, marks, AccountState(cash=1_000_000.0))
    else:
        result = _demo()
    print(json.dumps(result, indent=2))
