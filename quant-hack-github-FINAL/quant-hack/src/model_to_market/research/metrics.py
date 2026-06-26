"""Metrics and aggregation for strategy research.

Ranking is on risk-adjusted return (Sharpe) and turnover, never raw P&L. We also
aggregate across many seeds (each seed = one possible 5-day path) and report the
*spread*, because robustness across paths matters far more than one lucky run.
"""
from __future__ import annotations

import numpy as np

# A fixed annualisation constant used consistently across all candidates so the
# Sharpe numbers are comparable to one another (the absolute scale is arbitrary
# on synthetic data; the ranking is what matters).
STEPS_PER_YEAR = 365 * 24 * 60


def summarize(result, steps_per_year: int = STEPS_PER_YEAR) -> dict:
    return {
        "sharpe": result.sharpe(steps_per_year),
        "turnover": result.turnover(steps_per_year),
        "max_dd": result.max_drawdown(),
        "hit_rate": result.hit_rate(),
        "total_return": result.total_return(),
        "trades": result.trades,
        "rejects": result.rejects,
        "halts": result.halts,
    }


def aggregate(rows: list[dict]) -> dict:
    """Mean and std of each metric across seeds."""
    if not rows:
        return {}
    keys = rows[0].keys()
    out: dict = {}
    for k in keys:
        vals = np.array([r[k] for r in rows], dtype=float)
        out[f"{k}_mean"] = float(np.mean(vals))
        out[f"{k}_std"] = float(np.std(vals))
    return out


def corr_matrix(return_streams: dict[str, np.ndarray]) -> tuple[list[str], np.ndarray]:
    """Pearson correlation of per-step return streams across strategies.
    Low pairwise correlation is where risk-adjusted return is manufactured."""
    names = list(return_streams.keys())
    L = min(len(v) for v in return_streams.values())
    if L < 3:
        return names, np.eye(len(names))
    M = np.vstack([return_streams[n][:L] for n in names])
    # guard against zero-variance rows
    stds = M.std(axis=1)
    M = M[stds > 0]
    names = [n for n, s in zip(names, stds) if s > 0]
    if len(names) < 2:
        return names, np.eye(len(names))
    return names, np.corrcoef(M)


def diversification_ratio(names: list[str], C: np.ndarray) -> float:
    """Mean absolute off-diagonal correlation — lower is better-diversified."""
    n = len(names)
    if n < 2:
        return 0.0
    off = [abs(C[i, j]) for i in range(n) for j in range(n) if i != j]
    return float(np.mean(off))
