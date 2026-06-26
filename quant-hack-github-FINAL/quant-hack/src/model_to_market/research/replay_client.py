"""Deterministic replay venue for research.

Implements the ExchangeClient interface over a precomputed price matrix, so every
candidate strategy and every seed can be evaluated on *identical* data — the only
fair way to compare them. `reset()` rewinds to the start with a flat book, so the
same path can be replayed once per strategy without interference.

Fill model mirrors the live mock (cross the spread on market orders) and keeps the
same idempotency discipline, so research results reflect the real execution path.
"""
from __future__ import annotations

import uuid

import numpy as np

from model_to_market.core import (
    AccountState, AssetClass, Fill, Order, OrderStatus, OrderType, Position,
    Quote, Side, asset_class_of,
)
from model_to_market.execution.base import ExchangeClient

_HALF_SPREAD = {
    AssetClass.FX: 0.00005, AssetClass.GOLD: 0.0002,
    AssetClass.SILVER: 0.0004, AssetClass.CRYPTO: 0.0006,
}


class ReplayExchangeClient(ExchangeClient):
    def __init__(self, prices: dict[str, np.ndarray], starting_capital: float = 1_000_000.0):
        self._prices = prices
        self._T = min(len(v) for v in prices.values())
        self._cap = starting_capital
        self.reset()

    def reset(self) -> None:
        self._i = 0
        self._cash = self._cap
        self._positions: dict[str, Position] = {}
        self._seen: dict[str, Fill] = {}
        self._authed = False

    # --- interface -------------------------------------------------------
    def authenticate(self) -> bool:
        self._authed = True
        return True

    def step(self, n: int = 1) -> None:
        self._i = min(self._i + n, self._T - 1)

    def get_quote(self, symbol: str) -> Quote:
        mid = float(self._prices[symbol][self._i])
        hs = _HALF_SPREAD[asset_class_of(symbol)] * mid
        return Quote(symbol=symbol, bid=mid - hs, ask=mid + hs)

    def place_order(self, order: Order) -> Fill:
        if order.client_order_id in self._seen:
            return self._seen[order.client_order_id]
        q = self.get_quote(order.symbol)
        if order.order_type == OrderType.MARKET:
            price = q.ask if order.side == Side.BUY else q.bid
        else:
            price = order.limit_price if order.limit_price else q.mid
        signed = order.qty if order.side == Side.BUY else -order.qty
        self._apply(order.symbol, signed, price)
        fill = Fill(order_id=uuid.uuid4().hex, client_order_id=order.client_order_id,
                    symbol=order.symbol, side=order.side, qty=order.qty,
                    price=price, status=OrderStatus.FILLED)
        self._seen[order.client_order_id] = fill
        return fill

    def cancel_order(self, client_order_id: str) -> bool:
        return True

    def get_account_state(self) -> AccountState:
        positions = {s: Position(s, p.qty, p.avg_price) for s, p in self._positions.items()}
        return AccountState(cash=self._cash, positions=positions)

    # --- internals -------------------------------------------------------
    def _apply(self, symbol: str, signed_qty: float, price: float) -> None:
        self._cash -= signed_qty * price
        pos = self._positions.get(symbol, Position(symbol))
        new_qty = pos.qty + signed_qty
        if pos.qty == 0 or (pos.qty > 0) == (signed_qty > 0):
            denom = (abs(pos.qty) + abs(signed_qty)) or 1.0
            pos.avg_price = (pos.avg_price * abs(pos.qty) + price * abs(signed_qty)) / denom
        elif new_qty != 0 and (new_qty > 0) != (pos.qty > 0):
            pos.avg_price = price
        pos.qty = new_qty
        if abs(pos.qty) < 1e-12:
            self._positions.pop(symbol, None)
        else:
            self._positions[symbol] = pos
