"""A self-contained simulated venue.

Implements the full ExchangeClient surface with a synthetic random-walk price
feed and a simple fill model (cross the spread on market orders). Used by the
backtester and by the day-one smoke test so the entire system can run end to
end before any real credentials exist.

Idempotency and reconciliation are implemented here exactly as the live client
must implement them, so behaviour is identical when we swap clients.
"""
from __future__ import annotations

import json
import random
import uuid
from pathlib import Path

from model_to_market.core import (
    AccountState, AssetClass, Fill, Order, OrderStatus, OrderType, Position,
    Quote, Side, asset_class_of,
)
from model_to_market.execution.base import ExchangeClient

_SEED_PRICES = {
    "EURUSD": 1.10, "GBPUSD": 1.27, "USDJPY": 156.0, "AUDUSD": 0.66, "USDCAD": 1.36,
    "EURCHF": 0.94, "EURGBP": 0.85, "USDCHF": 0.89,
    "XAUUSD": 2350.0, "XAGUSD": 30.0,
    "BTCUSD": 68000.0, "ETHUSD": 3600.0, "SOLUSD": 150.0, "XRPUSD": 0.60, "BARUSD": 5.0,
}
_VOL = {  # per-step stdev as fraction of price
    AssetClass.FX: 0.0006, AssetClass.GOLD: 0.0015,
    AssetClass.SILVER: 0.0025, AssetClass.CRYPTO: 0.012,
}
_HALF_SPREAD = {  # half-spread as fraction of price
    AssetClass.FX: 0.00005, AssetClass.GOLD: 0.0002,
    AssetClass.SILVER: 0.0004, AssetClass.CRYPTO: 0.0006,
}


class MockExchangeClient(ExchangeClient):
    """A simulated venue. If `state_path` is given, the full venue state (cash,
    positions, processed orders, prices) is persisted to disk, so a *new* client
    pointed at the same path resumes the identical venue. This models the real
    world: the exchange survives our bot crashing, and recovery means reading
    truth back from it."""

    def __init__(self, starting_capital: float = 1_000_000.0, seed: int = 7,
                 state_path: str | Path | None = None):
        self._rng = random.Random(seed)
        self._px = dict(_SEED_PRICES)
        self._cash = starting_capital
        self._positions: dict[str, Position] = {}
        self._authed = False
        # idempotency ledger: client_order_id -> Fill (already-processed orders)
        self._seen: dict[str, Fill] = {}
        self._state_path = Path(state_path) if state_path else None
        if self._state_path and self._state_path.exists():
            self._load()

    # --- persistence -----------------------------------------------------
    def _save(self) -> None:
        if not self._state_path:
            return
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        blob = {
            "cash": self._cash,
            "px": self._px,
            "positions": {s: {"qty": p.qty, "avg_price": p.avg_price}
                          for s, p in self._positions.items()},
            "seen": {cid: {"order_id": f.order_id, "symbol": f.symbol,
                           "side": f.side.value, "qty": f.qty, "price": f.price,
                           "status": f.status.value} for cid, f in self._seen.items()},
        }
        tmp = self._state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(blob))
        tmp.replace(self._state_path)  # atomic write — survives a crash mid-save

    def _load(self) -> None:
        blob = json.loads(self._state_path.read_text())
        self._cash = blob["cash"]
        self._px = blob["px"]
        self._positions = {s: Position(s, d["qty"], d["avg_price"])
                           for s, d in blob["positions"].items()}
        self._seen = {cid: Fill(order_id=d["order_id"], client_order_id=cid,
                                symbol=d["symbol"], side=Side(d["side"]), qty=d["qty"],
                                price=d["price"], status=OrderStatus(d["status"]))
                      for cid, d in blob["seen"].items()}

    # --- interface -------------------------------------------------------
    def authenticate(self) -> bool:
        self._authed = True
        return True

    def _require_auth(self):
        if not self._authed:
            raise RuntimeError("not authenticated — call authenticate() first")

    def step(self, n: int = 1) -> None:
        """Advance the synthetic market by `n` ticks (test/backtest helper)."""
        for _ in range(n):
            for sym in self._px:
                vol = _VOL[asset_class_of(sym)]
                self._px[sym] *= (1.0 + self._rng.gauss(0, vol))
        self._save()

    def get_quote(self, symbol: str) -> Quote:
        self._require_auth()
        mid = self._px[symbol]
        hs = _HALF_SPREAD[asset_class_of(symbol)] * mid
        return Quote(symbol=symbol, bid=mid - hs, ask=mid + hs)

    def place_order(self, order: Order) -> Fill:
        self._require_auth()
        # Idempotency: same client_order_id returns the original fill.
        if order.client_order_id in self._seen:
            return self._seen[order.client_order_id]

        q = self.get_quote(order.symbol)
        if order.order_type == OrderType.MARKET:
            price = q.ask if order.side == Side.BUY else q.bid
            status = OrderStatus.FILLED
        else:  # LIMIT — fill only if marketable, else treat as resting/cancelled-on-read
            if order.limit_price is None:
                fill = self._reject(order)
                return fill
            crossable = (
                (order.side == Side.BUY and order.limit_price >= q.ask)
                or (order.side == Side.SELL and order.limit_price <= q.bid)
            )
            if not crossable:
                fill = self._reject(order, status=OrderStatus.NEW)
                return fill
            price = order.limit_price
            status = OrderStatus.FILLED

        signed = order.qty if order.side == Side.BUY else -order.qty
        self._apply_fill(order.symbol, signed, price)
        fill = Fill(
            order_id=uuid.uuid4().hex, client_order_id=order.client_order_id,
            symbol=order.symbol, side=order.side, qty=order.qty,
            price=price, status=status,
        )
        self._seen[order.client_order_id] = fill
        self._save()
        return fill

    def cancel_order(self, client_order_id: str) -> bool:
        self._require_auth()
        f = self._seen.get(client_order_id)
        if f is None:
            return True  # unknown id -> nothing resting; cancel is a no-op success
        if f.status == OrderStatus.NEW:
            f.status = OrderStatus.CANCELLED
            self._save()
            return True
        return False  # already filled, cannot cancel

    def get_account_state(self) -> AccountState:
        self._require_auth()
        # Return a *copy* so callers cannot mutate venue truth locally.
        positions = {s: Position(s, p.qty, p.avg_price) for s, p in self._positions.items()}
        return AccountState(cash=self._cash, positions=positions)

    # --- internals -------------------------------------------------------
    def _reject(self, order: Order, status: OrderStatus = OrderStatus.REJECTED) -> Fill:
        fill = Fill(
            order_id=uuid.uuid4().hex, client_order_id=order.client_order_id,
            symbol=order.symbol, side=order.side, qty=order.qty,
            price=0.0, status=status,
        )
        self._seen[order.client_order_id] = fill
        self._save()
        return fill

    def _apply_fill(self, symbol: str, signed_qty: float, price: float) -> None:
        self._cash -= signed_qty * price  # buying spends cash, selling adds
        pos = self._positions.get(symbol, Position(symbol))
        new_qty = pos.qty + signed_qty
        if pos.qty == 0 or (pos.qty > 0) == (signed_qty > 0):
            # opening or adding in same direction -> blended average price
            denom = (abs(pos.qty) + abs(signed_qty)) or 1.0
            pos.avg_price = (pos.avg_price * abs(pos.qty) + price * abs(signed_qty)) / denom
        elif new_qty != 0 and (new_qty > 0) != (pos.qty > 0):
            pos.avg_price = price  # flipped through zero
        pos.qty = new_qty
        if abs(pos.qty) < 1e-12:
            self._positions.pop(symbol, None)
        else:
            self._positions[symbol] = pos
