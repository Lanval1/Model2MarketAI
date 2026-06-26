"""Run the full stack end-to-end on the simulator and report the metrics the
leaderboard cares about (Sharpe first, then drawdown and turnover).

    python scripts/run_backtest.py [steps]

This is the harness from Phase 1's milestone: any strategy running live on the
simulator through the risk wall, with the AI overlay governing budgets.
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from config.settings import get_settings  # noqa: E402
from model_to_market.ai_layer.regime_agent import RegimeAgent  # noqa: E402
from model_to_market.backtest.harness import BacktestHarness  # noqa: E402
from model_to_market.execution import make_client  # noqa: E402
from model_to_market.monitoring.alerts import DecisionLog  # noqa: E402
from model_to_market.portfolio.construction import PortfolioConstructor  # noqa: E402
from model_to_market.risk.risk_wall import RiskWall  # noqa: E402
from model_to_market.signals.crypto_relval import CryptoRelativeValue  # noqa: E402
from model_to_market.signals.fx_momentum import FXMomentum  # noqa: E402
from model_to_market.signals.gold_silver_ratio import GoldSilverRatioReversion  # noqa: E402


def main() -> int:
    steps = int(sys.argv[1]) if len(sys.argv) > 1 else 3000
    s = get_settings()

    client = make_client(s)
    client.authenticate()

    strategies = [
        GoldSilverRatioReversion(),
        FXMomentum(),
        CryptoRelativeValue(),
    ]
    constructor = PortfolioConstructor(strategies, s.risk)
    risk_wall = RiskWall(s.risk)
    log = DecisionLog(ROOT / "data" / "decision_log.jsonl")
    agent = RegimeAgent(s, logger=log)  # uses heuristic in Phase 0 (no key)

    harness = BacktestHarness(client, constructor, risk_wall, agent,
                              regime_every=60, log=log)
    res = harness.run(steps=steps)

    print("== Backtest result (simulator) ==")
    print(f"strategies      : {', '.join(st.name for st in strategies)}")
    print(f"steps           : {steps}")
    print(f"total return    : {res.total_return():+.2%}")
    print(f"annualised Sharpe: {res.sharpe():.2f}")
    print(f"max drawdown    : {res.max_drawdown():.2%}")
    print(f"trades / rejects / halts : {res.trades} / {res.rejects} / {res.halts}")
    print(f"decision log    : {log.path}")
    print("\nNote: synthetic data — this validates the *plumbing and risk*, "
          "not alpha. Sharpe magnitude is not meaningful on a random feed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
