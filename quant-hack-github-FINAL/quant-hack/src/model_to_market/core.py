"""Core domain types shared across every module.

Kept deliberately small and dependency-free so that signals, risk, execution
and the AI layer all speak the same language. Nothing here knows about Syphonix,
Claude, or any external service — those live behind interfaces in their own
packages.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
import time
import uuid


class AssetClass(str, Enum):
    FX = "fx"
    GOLD = "gold"
    SILVER = "silver"
    CRYPTO = "crypto"


# --- official competition constants ---
MAX_LEVERAGE = 30.0       # 1:30 max leverage
STOP_OUT_LEVEL = 0.30     # positions force-liquidated when margin level hits 30%
INITIAL_CAPITAL = 1_000_000.0


class Side(str, Enum):
    BUY = "buy"
    SELL = "sell"


class OrderType(str, Enum):
    MARKET = "market"
    LIMIT = "limit"


class OrderStatus(str, Enum):
    NEW = "new"
    FILLED = "filled"
    CANCELLED = "cancelled"
    REJECTED = "rejected"


# Canonical instrument universe for the competition (FX · Gold · Silver · Crypto).
# Symbols are the keys every module uses; the exchange client maps them to the
# venue's own ticker strings.
UNIVERSE: dict[str, AssetClass] = {
    # Forex (8) — official competition scope
    "AUDUSD": AssetClass.FX,
    "EURCHF": AssetClass.FX,
    "EURGBP": AssetClass.FX,
    "EURUSD": AssetClass.FX,
    "GBPUSD": AssetClass.FX,
    "USDCAD": AssetClass.FX,
    "USDCHF": AssetClass.FX,
    "USDJPY": AssetClass.FX,
    # Metals (2)
    "XAUUSD": AssetClass.GOLD,    # gold spot
    "XAGUSD": AssetClass.SILVER,  # silver spot
    # Crypto (5)
    "BARUSD": AssetClass.CRYPTO,
    "BTCUSD": AssetClass.CRYPTO,
    "ETHUSD": AssetClass.CRYPTO,
    "SOLUSD": AssetClass.CRYPTO,
    "XRPUSD": AssetClass.CRYPTO,
}


def asset_class_of(symbol: str) -> AssetClass:
    return UNIVERSE[symbol]


@dataclass(frozen=True)
class Quote:
    """A single bid/ask snapshot for one symbol."""
    symbol: str
    bid: float
    ask: float
    ts: float = field(default_factory=time.time)

    @property
    def mid(self) -> float:
        return (self.bid + self.ask) / 2.0

    @property
    def spread(self) -> float:
        return self.ask - self.bid


@dataclass
class Order:
    """An order request. `client_order_id` is the idempotency key: a network
    retry that re-sends the same id must never create a second order."""
    symbol: str
    side: Side
    qty: float
    order_type: OrderType = OrderType.MARKET
    limit_price: Optional[float] = None
    client_order_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    reason: str = ""  # free-text provenance for the decision log / pitch evidence


@dataclass
class Fill:
    order_id: str
    client_order_id: str
    symbol: str
    side: Side
    qty: float
    price: float
    status: OrderStatus
    ts: float = field(default_factory=time.time)


@dataclass
class Position:
    symbol: str
    qty: float = 0.0          # signed: positive long, negative short
    avg_price: float = 0.0

    def market_value(self, mid: float) -> float:
        return self.qty * mid


@dataclass
class AccountState:
    """The single source of truth the system trusts: exchange state, never local
    assumptions. The reconciliation loop refreshes this from the venue."""
    cash: float
    positions: dict[str, Position] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)

    def equity(self, marks: dict[str, float]) -> float:
        eq = self.cash
        for sym, pos in self.positions.items():
            if sym in marks:
                eq += pos.market_value(marks[sym])
        return eq

    def gross_exposure(self, marks: dict[str, float]) -> float:
        return sum(abs(p.market_value(marks[s])) for s, p in self.positions.items() if s in marks)

    # --- competition margin model (max leverage 30x, stop-out at 30% level) ---
    def leverage(self, marks: dict[str, float]) -> float:
        eq = self.equity(marks)
        return (self.gross_exposure(marks) / eq) if eq > 0 else float("inf")

    def used_margin(self, marks: dict[str, float], max_leverage: float = MAX_LEVERAGE) -> float:
        return self.gross_exposure(marks) / max_leverage

    def margin_usage(self, marks: dict[str, float], max_leverage: float = MAX_LEVERAGE) -> float:
        """Used margin / equity — the rules' Margin Usage metric."""
        eq = self.equity(marks)
        return (self.used_margin(marks, max_leverage) / eq) if eq > 0 else float("inf")

    def margin_level(self, marks: dict[str, float], max_leverage: float = MAX_LEVERAGE) -> float:
        """Equity / used margin (MT-style, as a fraction; 0.30 = the stop-out).
        Returns +inf when there is no open margin."""
        um = self.used_margin(marks, max_leverage)
        return (self.equity(marks) / um) if um > 0 else float("inf")

    def net_directional_exposure(self, marks: dict[str, float]) -> float:
        """|sum of signed notional| / gross notional — the rules' directional
        concentration metric (1.0 = everything one way)."""
        gross = self.gross_exposure(marks)
        if gross <= 0:
            return 0.0
        net = abs(sum(p.market_value(marks[s]) for s, p in self.positions.items() if s in marks))
        return net / gross

    def largest_instrument_share(self, marks: dict[str, float]) -> float:
        """Largest single-instrument notional / gross notional (rules' single-
        instrument concentration)."""
        gross = self.gross_exposure(marks)
        if gross <= 0:
            return 0.0
        biggest = max((abs(p.market_value(marks[s])) for s, p in self.positions.items()
                       if s in marks), default=0.0)
        return biggest / gross
