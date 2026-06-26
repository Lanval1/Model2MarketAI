"""The risk wall is the survival layer; it gets the most tests."""
from config.settings import RiskLimits
from model_to_market.core import AccountState, Order, Position, Side
from model_to_market.risk.risk_wall import RiskWall, RejectReason


def _wall(clock_box, **limit_overrides):
    return RiskWall(RiskLimits(**limit_overrides), clock=lambda: clock_box[0])


def test_approves_normal_order():
    box = [0.0]
    wall = _wall(box)
    acct = AccountState(cash=1_000_000)
    d = wall.check(Order("EURUSD", Side.BUY, 100_000), acct, {"EURUSD": 1.10})
    assert d.approved and d.reason == RejectReason.OK


def test_rejects_bad_input():
    box = [0.0]
    wall = _wall(box)
    acct = AccountState(cash=1_000_000)
    bad_qty = wall.check(Order("EURUSD", Side.BUY, float("nan")), acct, {"EURUSD": 1.1})
    assert not bad_qty.approved and bad_qty.reason == RejectReason.BAD_INPUT
    no_mark = wall.check(Order("EURUSD", Side.BUY, 1000), acct, {})
    assert not no_mark.approved and no_mark.reason == RejectReason.BAD_INPUT


def test_position_cap():
    box = [0.0]
    wall = _wall(box, max_position_pct_equity=0.25)
    acct = AccountState(cash=1_000_000)
    # 25% of 1M equity = 250k notional cap; ~340k notional should fail
    d = wall.check(Order("BTCUSD", Side.BUY, 5.0), acct, {"BTCUSD": 68_000})
    assert not d.approved and d.reason in (RejectReason.POSITION_CAP, RejectReason.ASSET_BUDGET)


def test_crypto_budget_tighter_than_fx():
    box = [0.0]
    wall = _wall(box, max_gross_exposure_mult=3.0, max_position_pct_equity=1.0)
    acct = AccountState(cash=1_000_000)
    # crypto budget 0.15 * gross mult 3 * equity = 450k class cap
    ok = wall.check(Order("BTCUSD", Side.BUY, 1.0), acct, {"BTCUSD": 68_000})
    assert ok.approved
    big = wall.check(Order("BTCUSD", Side.BUY, 10.0), acct, {"BTCUSD": 68_000})
    assert not big.approved and big.reason == RejectReason.ASSET_BUDGET


def test_hard_leverage_cap():
    box = [0.0]
    wall = _wall(box, hard_max_leverage=12.0, max_gross_exposure_mult=20.0,
                 budget_fx=1.0, max_position_pct_equity=20.0)
    acct = AccountState(cash=1_000_000)
    # 15x leverage on a single FX order must be blocked by the hard 12x ceiling
    d = wall.check(Order("EURUSD", Side.BUY, 13_000_000), acct, {"EURUSD": 1.0})
    assert not d.approved and d.reason == RejectReason.LEVERAGE_CAP


def test_concentration_monitor_flags_breaches():
    box = [0.0]
    wall = _wall(box, max_single_instrument_frac=0.40, max_net_directional_frac=0.85)
    marks = {"BTCUSD": 68_000, "EURUSD": 1.10}
    # one dominant directional position -> both single-instrument and net-dir breach
    acct = AccountState(cash=0, positions={
        "BTCUSD": Position("BTCUSD", 10.0, 68_000),
        "EURUSD": Position("EURUSD", 50_000, 1.10),
    })
    breaches = wall.concentration_breaches(acct, marks)
    assert any("single-instrument" in b for b in breaches)
    assert any("net-directional" in b for b in breaches)


def test_drawdown_breaker_halts_and_recovers():
    box = [0.0]
    wall = _wall(box, daily_drawdown_halt=0.04, cooldown_minutes=60)
    acct = AccountState(cash=1_000_000)
    wall.update_equity(1_000_000)             # set peak
    tripped = wall.update_equity(950_000)     # -5% > 4% halt
    assert tripped and wall.is_halted()
    d = wall.check(Order("EURUSD", Side.BUY, 1000), acct, {"EURUSD": 1.1})
    assert not d.approved and d.reason == RejectReason.HALTED
    box[0] += 61 * 60                          # advance past cooldown
    assert not wall.is_halted()


def test_regime_multipliers_are_clamped():
    box = [0.0]
    wall = _wall(box)
    wall.apply_regime_multipliers({list(wall.state.budget_mult)[0]: 99.0})
    # even an absurd model value is clamped to <= 1.5
    assert max(wall.state.budget_mult.values()) <= 1.5


def test_flatten_orders_reverse_positions():
    box = [0.0]
    wall = _wall(box)
    acct = AccountState(cash=0, positions={
        "EURUSD": Position("EURUSD", 100_000, 1.1),
        "BTCUSD": Position("BTCUSD", -2.0, 68_000),
    })
    orders = {o.symbol: o for o in wall.flatten_orders(acct)}
    assert orders["EURUSD"].side == Side.SELL
    assert orders["BTCUSD"].side == Side.BUY
