"""Live entrypoint — assemble the full stack and run the hardened loop.

Invoked by the supervisor (and runnable directly). Wires persistent state paths
so a crash/restart recovers cleanly: venue truth from the exchange, risk state
(peak equity, halt window) from disk, decision log appended.

    python -m model_to_market.live.run_live
"""
from __future__ import annotations

import os
import sys
from pathlib import Path


def _bootstrap_path() -> Path:
    # works whether launched as a module or a script in the container
    here = Path(__file__).resolve()
    root = here.parents[3]  # .../quant-hack
    sys.path.insert(0, str(root / "src"))
    sys.path.insert(0, str(root))
    return root


def build_runner(settings=None, calendar=None, max_cycles=None):
    root = _bootstrap_path()
    from config.settings import get_settings
    from model_to_market.ai_layer.regime_agent import RegimeAgent
    from model_to_market.backtest.harness import TradingEngine
    from model_to_market.execution import make_client
    from model_to_market.live.calendar import CompetitionCalendar
    from model_to_market.live.runner import LiveRunner, RunnerConfig
    from model_to_market.monitoring.alerts import Alerter, DecisionLog
    from model_to_market.monitoring.logging_setup import get_logger
    from model_to_market.portfolio.construction import PortfolioConstructor
    from model_to_market.risk.risk_wall import RiskWall
    from model_to_market.signals.crypto_relval import CryptoRelativeValue
    from model_to_market.signals.fx_momentum import FXMomentum
    from model_to_market.signals.gold_silver_ratio import GoldSilverRatioReversion

    s = settings or get_settings()
    state_dir = Path(s.state_dir)
    state_dir.mkdir(parents=True, exist_ok=True)

    log = get_logger()
    alerter = Alerter(s.alert_webhook_url, s.heartbeat_seconds)
    dlog = DecisionLog(state_dir / "decision_log.jsonl")

    venue_path = (state_dir / "venue_state.json") if s.mode == "mock" else None
    client = make_client(s, venue_state_path=venue_path)

    strategies = [GoldSilverRatioReversion(), FXMomentum(), CryptoRelativeValue()]
    constructor = PortfolioConstructor(strategies, s.risk)
    risk_wall = RiskWall(s.risk, state_path=state_dir / "risk_state.json")
    agent = RegimeAgent(s, logger=dlog)

    engine = TradingEngine(client, constructor, risk_wall, agent,
                           alerter=alerter, log=dlog,
                           regime_every=max(1, s.regime_loop_minutes))

    cal = calendar or CompetitionCalendar()
    loop_seconds = _env_float("LOOP_SECONDS", default=5.0)
    cfg = RunnerConfig(max_cycles=max_cycles, loop_seconds=loop_seconds)
    # advance the simulated venue each cycle when on the mock; live market self-moves
    tick_hook = (lambda: client.step(3)) if s.mode == "mock" else None

    runner = LiveRunner(engine, cal, s, cfg, alerter=alerter, logger=log,
                        tick_hook=tick_hook)

    # warm up the rolling history so strategies are ready immediately on the sim
    if s.mode == "mock":
        client.authenticate()
        for _ in range(300):
            client.step()
            engine.hist.update(client.get_marks(engine.symbols))
    return runner


def main() -> int:
    # optional liveness endpoint for Northflank health checks
    health_port = _env_int("HEALTH_PORT")
    if health_port:
        from config.settings import get_settings
        from model_to_market.live.health import HealthServer
        HealthServer(get_settings().state_dir, health_port).start()
    runner = build_runner(max_cycles=_env_int("MAX_CYCLES"))
    runner.run()
    return 0


def _env_int(name, default=None):
    v = os.environ.get(name)
    try:
        return int(v) if v not in (None, "") else default
    except ValueError:
        return default


def _env_float(name, default=0.0):
    v = os.environ.get(name)
    try:
        return float(v) if v not in (None, "") else default
    except ValueError:
        return default


if __name__ == "__main__":
    raise SystemExit(main())
