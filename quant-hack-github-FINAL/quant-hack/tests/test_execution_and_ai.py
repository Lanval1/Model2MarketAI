from config.settings import get_settings
from model_to_market.ai_layer.schemas import RegimeVerdict
from model_to_market.core import Order, OrderType, Side
from model_to_market.execution.mock import MockExchangeClient


def test_idempotent_order_submission():
    c = MockExchangeClient()
    c.authenticate()
    o = Order("XAUUSD", Side.BUY, 1.0)
    f1 = c.place_order(o)
    f2 = c.place_order(o)             # same client_order_id
    assert f1.order_id == f2.order_id
    # only one unit of position despite two submissions
    assert abs(c.get_account_state().positions["XAUUSD"].qty - 1.0) < 1e-9


def test_market_buy_then_state_readback():
    c = MockExchangeClient()
    c.authenticate()
    c.place_order(Order("BTCUSD", Side.BUY, 0.5))
    st = c.get_account_state()
    assert st.positions["BTCUSD"].qty == 0.5
    assert st.cash < 1_000_000        # cash spent


def test_returned_state_is_isolated_copy():
    c = MockExchangeClient()
    c.authenticate()
    c.place_order(Order("EURUSD", Side.BUY, 1000))
    st = c.get_account_state()
    st.positions["EURUSD"].qty = 999_999   # mutate the copy
    st.cash = -1
    # venue truth is unaffected
    assert c.get_account_state().positions["EURUSD"].qty == 1000


def test_quote_has_positive_spread():
    c = MockExchangeClient()
    c.authenticate()
    q = c.get_quote("XAGUSD")
    assert q.ask > q.bid > 0


def test_regime_schema_rejects_out_of_range():
    import pytest
    with pytest.raises(Exception):
        RegimeVerdict.model_validate({"regime": "risk_on", "confidence": 5.0})


def test_conservative_default_is_derisked():
    d = RegimeVerdict.conservative_default("x")
    assert d.crypto_mult <= 0.5 and d.confidence == 0.0
