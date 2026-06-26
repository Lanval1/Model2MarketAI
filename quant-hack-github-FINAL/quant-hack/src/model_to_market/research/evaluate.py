"""The Phase 2 research orchestrator.

Runs candidate strategies in parallel on the simulator and ranks them on Sharpe
and turnover; checks return correlation (6.3); demonstrates the AI overlay's
effect in stress (6.2); and runs a parameter-robustness scan to guard against
overfitting. Everything is seed-averaged for robustness.
"""
from __future__ import annotations

import numpy as np

from config.settings import Settings
from model_to_market.backtest.harness import BacktestHarness
from model_to_market.core import AssetClass
from model_to_market.portfolio.construction import PortfolioConstructor
from model_to_market.research import metrics, scenarios
from model_to_market.research.replay_client import ReplayExchangeClient
from model_to_market.risk.risk_wall import RiskWall
from model_to_market.signals.crypto_relval import CryptoRelativeValue
from model_to_market.signals.fx_momentum import FXMomentum
from model_to_market.signals.gold_silver_ratio import GoldSilverRatioReversion

# strategy factories — fresh instances per run (strategies hold no state, but we
# keep this discipline so runs are guaranteed independent)
def gs(**kw):  # gold/silver ratio
    return lambda: GoldSilverRatioReversion(**kw)


def fx():
    return FXMomentum()


def cr():
    return CryptoRelativeValue()


CANDIDATES = {
    "gold_silver_ratio": [gs()],
    "fx_momentum": [fx],
    "crypto_relval": [cr],
    "FULL_BOOK": [gs(), fx, cr],
    "FULL_BOOK_no_AI": [gs(), fx, cr],   # same book, overlay disabled
}


def run_once(prices, factories, settings: Settings, *, use_ai: bool,
             warmup: int = 300, steps: int = 900, regime_every: int = 40,
             track_exposure: bool = False):
    """Evaluate one configuration on one price matrix; return its EngineResult."""
    from model_to_market.ai_layer.regime_agent import RegimeAgent
    client = ReplayExchangeClient(prices, settings.starting_capital)
    strategies = [f() for f in factories]
    constructor = PortfolioConstructor(strategies, settings.risk)
    risk_wall = RiskWall(settings.risk)            # in-memory only for research
    agent = RegimeAgent(settings) if use_ai else None
    harness = BacktestHarness(client, constructor, risk_wall, agent,
                              regime_every=regime_every, track_exposure=track_exposure)
    return harness.run(steps=steps, warmup=warmup)


# ---------------- 1. parallel ranking across seeds ----------------
def rank_candidates(settings: Settings, scenario: str = "mixed",
                    seeds: int = 6, T: int = 1300, **run_kw) -> dict:
    rows: dict[str, list[dict]] = {name: [] for name in CANDIDATES}
    for seed in range(seeds):
        prices = scenarios.generate(scenario, T=T, seed=seed)
        for name, factories in CANDIDATES.items():
            use_ai = name != "FULL_BOOK_no_AI"
            res = run_once(prices, factories, settings, use_ai=use_ai, **run_kw)
            rows[name].append(metrics.summarize(res))
    table = {name: metrics.aggregate(r) for name, r in rows.items()}
    # rank by mean Sharpe (desc), then lower turnover
    ranking = sorted(table.items(),
                     key=lambda kv: (-kv[1]["sharpe_mean"], kv[1]["turnover_mean"]))
    return {"scenario": scenario, "seeds": seeds,
            "table": table, "order": [n for n, _ in ranking]}


# ---------------- 2. specialisation matrix (does each strat harvest its structure?) ----------------
def specialisation_matrix(settings: Settings, seeds: int = 3, T: int = 1300,
                          **run_kw) -> dict:
    strats = {"gold_silver_ratio": [gs()], "fx_momentum": [fx],
              "crypto_relval": [cr]}
    scen = ["noise", "mean_revert_metals", "trend_fx", "coint_crypto"]
    out: dict[str, dict[str, float]] = {}
    for sc in scen:
        out[sc] = {}
        for sname, factories in strats.items():
            sharpes = []
            for seed in range(seeds):
                prices = scenarios.generate(sc, T=T, seed=seed)
                res = run_once(prices, factories, settings, use_ai=False, **run_kw)
                sharpes.append(res.sharpe(metrics.STEPS_PER_YEAR))
            out[sc][sname] = float(np.mean(sharpes))
    return out


# ---------------- 3. correlation of strategy return streams ----------------
def correlation(settings: Settings, scenario: str = "mixed", seed: int = 0,
                **run_kw) -> dict:
    prices = scenarios.generate(scenario, T=run_kw.get("T", 1300), seed=seed)
    run_kw.pop("T", None)
    streams: dict[str, np.ndarray] = {}
    for sname, factories in {"gold_silver_ratio": [gs()], "fx_momentum": [fx],
                             "crypto_relval": [cr]}.items():
        res = run_once(prices, factories, settings, use_ai=False, **run_kw)
        streams[sname] = res.returns()
    names, C = metrics.corr_matrix(streams)
    return {"names": names, "matrix": C.tolist(),
            "avg_abs_offdiag": metrics.diversification_ratio(names, C)}


# ---------------- 4. AI overlay A/B in stress ----------------
def _crypto_gross_in_window(res, T, warmup, steps) -> tuple[float, float]:
    """Return (mean crypto gross frac inside the shock window, outside it)."""
    frac = np.array(res.crypto_gross_frac, dtype=float)
    if frac.size == 0:
        return 0.0, 0.0
    s0, s1 = scenarios.stress_window(T)
    # map price-index window into run-step space: step k -> price idx warmup+1+k
    ws = max(0, s0 - warmup - 1)
    we = min(frac.size, s1 - warmup - 1)
    inside = frac[ws:we]
    outside = np.concatenate([frac[:ws], frac[we:]]) if we > ws else frac
    return (float(np.mean(inside)) if inside.size else 0.0,
            float(np.mean(outside)) if outside.size else 0.0)


def ai_overlay_ab(settings: Settings, seeds: int = 6, T: int = 1300,
                  warmup: int = 300, steps: int = 900, **run_kw) -> dict:
    on, off = [], []
    cg_on_in, cg_on_out, cg_off_in = [], [], []
    for seed in range(seeds):
        prices = scenarios.generate("stress", T=T, seed=seed)
        r_on = run_once(prices, [gs(), fx, cr], settings, use_ai=True,
                        warmup=warmup, steps=steps, track_exposure=True, **run_kw)
        r_off = run_once(prices, [gs(), fx, cr], settings, use_ai=False,
                         warmup=warmup, steps=steps, track_exposure=True, **run_kw)
        on.append(metrics.summarize(r_on))
        off.append(metrics.summarize(r_off))
        inn, out = _crypto_gross_in_window(r_on, T, warmup, steps)
        cg_on_in.append(inn)
        cg_on_out.append(out)
        cg_off_in.append(_crypto_gross_in_window(r_off, T, warmup, steps)[0])
    return {"overlay_on": metrics.aggregate(on),
            "overlay_off": metrics.aggregate(off),
            "crypto_gross_calm": float(np.mean(cg_on_out)),    # outside shock, overlay on
            "crypto_gross_shock_on": float(np.mean(cg_on_in)),
            "crypto_gross_shock_off": float(np.mean(cg_off_in))}


# ---------------- 5. parameter robustness (overfitting guard) ----------------
def robustness_scan(settings: Settings, seeds: int = 3, T: int = 1300,
                    **run_kw) -> dict:
    windows = [180, 240, 300]
    entry_zs = [0.75, 1.0, 1.5]
    grid: dict[str, float] = {}
    for w in windows:
        for z in entry_zs:
            sharpes = []
            for seed in range(seeds):
                prices = scenarios.generate("mean_revert_metals", T=T, seed=seed)
                res = run_once(prices, [gs(window=w, entry_z=z)], settings,
                               use_ai=False, **run_kw)
                sharpes.append(res.sharpe(metrics.STEPS_PER_YEAR))
            grid[f"w{w}_z{z}"] = float(np.mean(sharpes))
    vals = np.array(list(grid.values()))
    # plateau if the spread of Sharpe across nearby params is small vs its level
    plateau = float(np.std(vals) / (abs(np.mean(vals)) + 1e-9))
    return {"grid": grid, "mean": float(np.mean(vals)),
            "std": float(np.std(vals)), "rel_spread": plateau}
