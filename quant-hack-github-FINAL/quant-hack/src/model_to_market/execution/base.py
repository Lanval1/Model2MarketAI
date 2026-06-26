"""The exchange interface.

Every other module talks to *this*, never to Syphonix directly. The backtester
runs against `MockExchangeClient`; on day one of the live week we swap in
`SyphonixClient` and nothing upstream changes. That swap-ability is the whole
point of Phase 1's "infrastructure before alpha".
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from model_to_market.core import AccountState, Fill, Order, Quote


class ExchangeClient(ABC):
    """Minimal surface the system needs. Implementations must be idempotent on
    `place_order` (keyed by `Order.client_order_id`) and must let callers trust
    *exchange* state via `get_account_state`, never local bookkeeping."""

    @abstractmethod
    def authenticate(self) -> bool:
        """Return True once credentials are accepted. Day-one DoD step 1."""

    @abstractmethod
    def get_quote(self, symbol: str) -> Quote:
        """Pull a current price. Day-one DoD step 2."""

    @abstractmethod
    def place_order(self, order: Order) -> Fill:
        """Submit an order idempotently. Re-sending the same client_order_id
        must return the original fill, never create a duplicate. DoD step 3."""

    @abstractmethod
    def cancel_order(self, client_order_id: str) -> bool:
        """Cancel a resting order. DoD step 3 (cancel)."""

    @abstractmethod
    def get_account_state(self) -> AccountState:
        """Authoritative positions + cash from the venue. DoD step 4 (read back)."""

    # convenience -----------------------------------------------------------
    def get_marks(self, symbols: list[str]) -> dict[str, float]:
        return {s: self.get_quote(s).mid for s in symbols}
