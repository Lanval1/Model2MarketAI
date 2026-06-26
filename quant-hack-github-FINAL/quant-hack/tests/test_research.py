"""Phase 2 research tests: scenario generator, replay venue, metrics, evaluation."""
import numpy as np

from config.settings import Settings
from model_to_market.core import Order, Side, UNIVERSE
from model_to_market.research import evaluate, metrics, scenarios
from model_to_market.research.replay_client import ReplayExchangeClient


# ---------------- scenarios ----------------
def test_scenario_shape_and_reproducibility():
    a = scenarios.generate("mixed", T=500, seed=3)
    b = scenarios.generate("mixed", T=500, seed=3)
    assert set(a.keys()) == set(UNIVERSE.keys())
    assert all(len(v) == 500 for v in a.values())
    for k in a:
        assert np.allclose(a[k], b[k])           # deterministic
    c = scenarios.generate("mixed", T=500, seed=4)
    assert not np.allclose(a["BTCUSD"], c["BTCUSD"])  # seed changes path


def test_mean_revert_metals_ratio_is_stationary_ish():
    px = scenarios.generate("mean_revert_metals", T=2000, seed=1)
    ratio = px["XAUUSD"] / px["XAGUSD"]
    # lag-1 autocorrelation of ratio *changes* should be negative (mean reversion)
    d = np.diff(ratio)
    ac1 = np.corrcoef(d[:-1], d[1:])[0, 1]
    assert ac1 < 0


# ---------------- replay client ----------------
def test_replay_fills_and_idempotency():
    px = scenarios.generate("noise", T=100, seed=0)
    c = ReplayExchangeClient(px)
    c.authenticate()
    o = Order("BTCUSD", Side.BUY, 0.5)
    f1 = c.place_order(o)
    f2 = c.place_order(o)                 # idempotent
    assert f1.order_id == f2.order_id
    assert c.get_account_state().positions["BTCUSD"].qty == 0.5
    q = c.get_quote("BTCUSD")
    assert q.ask > q.bid > 0


def test_replay_reset_and_step_clamp():
    px = scenarios.generate("noise", T=50, seed=0)
    c = ReplayExchangeClient(px)
    c.authenticate()
    c.place_order(Order("EURUSD", Side.BUY, 1000))
    c.step(999)                          # clamps at end, no error
    c.reset()
    assert c.get_account_state().positions == {}
    assert c.get_account_state().cash == 1_000_000.0


# ---------------- metrics ----------------
def test_corr_matrix_identity_for_identical_streams():
    r = np.random.default_rng(0).normal(size=200)
    names, C = metrics.corr_matrix({"a": r, "b": r.copy()})
    assert C.shape == (2, 2)
    assert abs(C[0, 1] - 1.0) < 1e-9


def test_aggregate_mean_std():
    rows = [{"sharpe": 1.0}, {"sharpe": 3.0}]
    agg = metrics.aggregate(rows)
    assert agg["sharpe_mean"] == 2.0 and abs(agg["sharpe_std"] - 1.0) < 1e-9


# ---------------- evaluation ----------------
def test_run_once_produces_equity_curve():
    s = Settings(mode="mock")
    px = scenarios.generate("mean_revert_metals", T=700, seed=0)
    res = evaluate.run_once(px, [evaluate.gs()], s, use_ai=False,
                            warmup=300, steps=150)
    assert len(res.equity_curve) > 100
    assert res.turnover() >= 0.0


def test_gold_silver_prefers_its_structure_over_noise():
    """Sanity: the strategy should score higher on its target structure than on
    pure noise — proof the research machinery detects structure."""
    s = Settings(mode="mock")
    sp = metrics.STEPS_PER_YEAR
    sharpe_struct, sharpe_noise = [], []
    for seed in range(2):
        struct = scenarios.generate("mean_revert_metals", T=900, seed=seed)
        noise = scenarios.generate("noise", T=900, seed=seed)
        sharpe_struct.append(evaluate.run_once(struct, [evaluate.gs()], s,
                             use_ai=False, warmup=300, steps=300).sharpe(sp))
        sharpe_noise.append(evaluate.run_once(noise, [evaluate.gs()], s,
                            use_ai=False, warmup=300, steps=300).sharpe(sp))
    assert np.mean(sharpe_struct) > np.mean(sharpe_noise)
