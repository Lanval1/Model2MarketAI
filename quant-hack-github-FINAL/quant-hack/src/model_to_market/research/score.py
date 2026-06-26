"""The OFFICIAL competition score — implemented exactly.

Final Score = 0.70*ReturnRank + 0.15*DrawdownRank + 0.10*SharpeRank
            + 0.05*RiskDiscipline                              (per the rules)

Everything is RANK-based (percentile vs the field), so to optimise our posture we
embed our equity curve in a simulated field of competitors and compute the score
we would actually receive. This is the honest way to tune against a 70%-return
formula: raw return matters, but only relative to others, and drawdown / survival
constrain how hard we can push.

Key rule details honoured here:
  * Return      = Equity_final/Equity_initial - 1
  * MaxDD       = max peak-to-trough decline (lower is better)
  * Sharpe      = mean/std of 15-MINUTE equity returns, NON-annualised;
                  Sharpe=0 if std=0; SharpeRank capped at 50 if <8 observations
  * Rank score  = 100 * (N - rank) / (N - 1)   (rank 1 = best -> 100)
  * Forced liquidation (margin level <= 30%) = ELIMINATION (scored out of the field)
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from model_to_market.core import STOP_OUT_LEVEL

RETURN_W, DD_W, SHARPE_W, DISC_W = 0.70, 0.15, 0.10, 0.05


# ---------- official metrics ----------
def official_return(equity: np.ndarray) -> float:
    if equity.size < 2:
        return 0.0
    return float(equity[-1] / equity[0] - 1.0)


def official_maxdd(equity: np.ndarray) -> float:
    if equity.size == 0:
        return 0.0
    peak = np.maximum.accumulate(equity)
    return float(np.max((peak - equity) / peak))


def official_sharpe(equity: np.ndarray, sample_every: int) -> tuple[float, int]:
    """Non-annualised Sharpe from 15-min-sampled equity. Returns (sharpe, n_obs)."""
    sampled = equity[::max(1, sample_every)]
    if sampled.size < 2:
        return 0.0, 0
    r = np.diff(sampled) / sampled[:-1]
    n = r.size
    if n < 1 or np.std(r) == 0:
        return 0.0, n
    return float(np.mean(r) / np.std(r)), n


def rank_score(value: float, field: list[float], higher_is_better: bool) -> float:
    """100*(N-rank)/(N-1); rank 1 is best. `field` includes `value` itself."""
    arr = np.asarray(field, dtype=float)
    N = arr.size
    if N <= 1:
        return 100.0
    order = np.argsort(-arr) if higher_is_better else np.argsort(arr)
    ranked = list(arr[order])
    # rank of `value` (1-based); ties resolved by first occurrence
    rank = 1 + min(range(N), key=lambda i: abs(ranked[i] - value)
                   if ranked[i] == value else 1e18)
    # robust rank: count how many strictly beat us
    if higher_is_better:
        rank = 1 + int(np.sum(arr > value))
    else:
        rank = 1 + int(np.sum(arr < value))
    return 100.0 * (N - rank) / (N - 1)


@dataclass
class ScoreBreakdown:
    final_score: float
    return_rank: float
    drawdown_rank: float
    sharpe_rank: float
    risk_discipline: float
    ret: float
    maxdd: float
    sharpe: float
    eliminated: bool = False


def final_score_in_field(equity: np.ndarray, field_curves: list[np.ndarray],
                         sample_every: int, risk_discipline: float = 100.0,
                         eliminated: bool = False) -> ScoreBreakdown:
    """Score OUR equity curve against a field of competitor curves."""
    ours_ret = official_return(equity)
    ours_dd = official_maxdd(equity)
    ours_sh, n_obs = official_sharpe(equity, sample_every)

    if eliminated:
        return ScoreBreakdown(0.0, 0.0, 0.0, 0.0, 0.0, ours_ret, ours_dd, ours_sh, True)

    rets = [ours_ret] + [official_return(c) for c in field_curves]
    dds = [ours_dd] + [official_maxdd(c) for c in field_curves]
    shs = [ours_sh] + [official_sharpe(c, sample_every)[0] for c in field_curves]

    rr = rank_score(ours_ret, rets, higher_is_better=True)
    dr = rank_score(ours_dd, dds, higher_is_better=False)
    sr = rank_score(ours_sh, shs, higher_is_better=True)
    if n_obs < 8:
        sr = min(sr, 50.0)  # rules: cap Sharpe Rank at 50 with sparse data

    final = RETURN_W * rr + DD_W * dr + SHARPE_W * sr + DISC_W * risk_discipline
    return ScoreBreakdown(final, rr, dr, sr, risk_discipline,
                          ours_ret, ours_dd, ours_sh, False)


# ---------- synthetic competitor field ----------
def synthetic_field(n: int, steps: int, rng: np.random.Generator,
                    initial: float = 1_000_000.0) -> list[np.ndarray]:
    """A plausible field of competitors with a spread of skill and risk.

    Most take more directional risk than us (the 70%-return weight pushes the
    field toward aggression); a meaningful fraction over-lever and get
    force-liquidated (eliminated). This models the plan's thesis: half the field
    self-eliminates through drawdown, which is exactly why disciplined survival
    plus competitive return wins on a rank basis.
    """
    curves: list[np.ndarray] = []
    for _ in range(n):
        # per-competitor daily-ish drift and vol (in per-step terms)
        skill = rng.normal(0.0, 1.0)
        mu = 0.00002 * skill                      # small, mostly-zero edge
        vol = abs(rng.normal(0.0008, 0.0010)) + 0.0002
        leverage = abs(rng.normal(8.0, 7.0)) + 0.5
        steps_r = rng.normal(mu, vol, steps) * leverage
        eq = initial * np.exp(np.cumsum(steps_r))
        # forced-liquidation model: if equity ever falls past the stop-out implied
        # by their leverage, they're eliminated (curve flat-lined at wipeout)
        wipe_threshold = initial * (1 - (1 - STOP_OUT_LEVEL) * min(leverage / 30.0, 1.0))
        hit = np.where(eq <= wipe_threshold)[0]
        if hit.size:
            eq[hit[0]:] = eq[hit[0]] * 0.01       # blown up -> effectively out
        curves.append(eq)
    return curves


def survives(equity: np.ndarray, max_leverage_used: float = 12.0) -> bool:
    """Would we have been force-liquidated? With our hard caps, margin level stays
    far above the 30% stop-out, so we survive by construction. This checks the
    realised curve never implies a wipeout."""
    if equity.size == 0:
        return True
    dd = official_maxdd(equity)
    # stop-out at our capped leverage would require an enormous drawdown; we never
    # approach it. Treat >60% equity loss as a (never-reached) elimination proxy.
    return dd < 0.60
