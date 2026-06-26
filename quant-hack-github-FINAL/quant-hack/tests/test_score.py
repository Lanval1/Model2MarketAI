"""Tests for the official Final Score model."""
import numpy as np

from model_to_market.research import score


def test_official_return_and_maxdd():
    eq = np.array([100.0, 110.0, 99.0, 120.0])
    assert abs(score.official_return(eq) - 0.20) < 1e-9
    # peak 110 -> trough 99 = 10% drawdown
    assert abs(score.official_maxdd(eq) - (11.0 / 110.0)) < 1e-9


def test_rank_score_best_and_worst():
    field = [0.10, 0.05, -0.02, 0.20]   # includes the value under test
    assert score.rank_score(0.20, field, higher_is_better=True) == 100.0   # best return
    assert score.rank_score(-0.02, field, higher_is_better=True) == 0.0    # worst
    # drawdown: lower is better
    dds = [0.10, 0.05, 0.30]
    assert score.rank_score(0.05, dds, higher_is_better=False) == 100.0


def test_sharpe_zero_when_flat():
    eq = np.full(100, 1_000_000.0)
    sh, n = score.official_sharpe(eq, sample_every=15)
    assert sh == 0.0


def test_final_score_weights_and_discipline():
    eq = np.linspace(1_000_000, 1_100_000, 200)        # steady winner
    field = [np.linspace(1_000_000, 1_000_000, 200) for _ in range(10)]  # flat field
    sb = score.final_score_in_field(eq, field, sample_every=15, risk_discipline=100.0)
    # we beat a flat field on return and drawdown -> high score, full discipline
    assert sb.return_rank == 100.0 and sb.drawdown_rank >= 0.0
    assert 0.0 <= sb.final_score <= 100.0
    assert sb.risk_discipline == 100.0


def test_eliminated_scores_zero():
    eq = np.array([1_000_000.0, 900_000.0])
    sb = score.final_score_in_field(eq, [eq], sample_every=15, eliminated=True)
    assert sb.final_score == 0.0 and sb.eliminated


def test_synthetic_field_has_blowups():
    rng = np.random.default_rng(0)
    curves = score.synthetic_field(80, 400, rng)
    assert len(curves) == 80
    # at least some competitors should be eliminated (curve collapses)
    rets = [score.official_return(c) for c in curves]
    assert min(rets) < -0.5
