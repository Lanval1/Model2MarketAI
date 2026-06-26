"""Day-one definition of done (plan, Phase 0).

"By end of Jun 15 you should be able to: authenticate to Syphonix, pull a price,
place and cancel a test order, and read it back from exchange state."

This script exercises exactly those four steps through the ExchangeClient
interface. In Phase 0 it runs against the MockExchangeClient; on day one set
MODE=live in .env and it runs the identical checks against Syphonix — no code
change. Run:  python scripts/day_one_smoke_test.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from config.settings import get_settings  # noqa: E402
from model_to_market.core import Order, OrderType, Side  # noqa: E402
from model_to_market.execution import make_client  # noqa: E402


def main() -> int:
    s = get_settings()
    client = make_client(s)
    print(f"== Day-one smoke test  (mode={s.mode}) ==")

    # 1. authenticate
    assert client.authenticate(), "authentication failed"
    print("[1/4] authenticated ........................ OK")

    # 2. pull a price
    q = client.get_quote("XAUUSD")
    assert q.ask > q.bid > 0, "bad quote"
    print(f"[2/4] pulled price XAUUSD bid={q.bid:.2f} ask={q.ask:.2f} .. OK")

    # 3a. place a small test order (idempotency demonstrated by re-send)
    order = Order(symbol="XAUUSD", side=Side.BUY, qty=1.0,
                  order_type=OrderType.MARKET, reason="smoke_test")
    fill1 = client.place_order(order)
    fill2 = client.place_order(order)  # same client_order_id -> must NOT duplicate
    assert fill1.order_id == fill2.order_id, "idempotency broken: duplicate order!"
    print(f"[3/4] placed order filled @ {fill1.price:.2f}; "
          f"re-send idempotent ..... OK")

    # 3b. cancel path (place a far limit so it rests, then cancel)
    resting = Order(symbol="XAUUSD", side=Side.BUY, qty=1.0,
                    order_type=OrderType.LIMIT, limit_price=q.bid * 0.5,
                    reason="smoke_cancel")
    client.place_order(resting)
    assert client.cancel_order(resting.client_order_id), "cancel failed"
    print("[3/4] cancel resting order ................. OK")

    # 4. read back exchange state
    state = client.get_account_state()
    pos = state.positions.get("XAUUSD")
    assert pos is not None and abs(pos.qty - 1.0) < 1e-9, "position read-back wrong"
    print(f"[4/4] read back state: cash=${state.cash:,.0f} "
          f"XAUUSD qty={pos.qty:.2f} ... OK")

    print("\nDay-one definition of done: PASSED ✅  (swap MODE=live at kickoff)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
