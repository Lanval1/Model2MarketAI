"""Live Syphonix venue client.

Wraps the competition API end to end with the disciplines from Phase 1.5.1:
  * retry with exponential backoff on every call
  * idempotent order submission keyed by client_order_id
  * a reconciliation loop that trusts exchange state over local state

The exact endpoint paths / payloads are filled in at kickoff (Jun 15) when the
API docs and credentials are issued — marked with TODO(kickoff). Until then the
structure, error handling, and idempotency are already built and tested via the
mock, so day one is a thin mapping exercise, not new infrastructure.
"""
from __future__ import annotations

import time
from typing import Any, Callable

try:
    import requests  # provisioned in the live image
except Exception:  # pragma: no cover - requests optional in Phase 0
    requests = None  # type: ignore

from model_to_market.core import (
    AccountState, Fill, Order, OrderStatus, Position, Quote, Side,
)
from model_to_market.execution.base import ExchangeClient


def with_backoff(fn: Callable[..., Any], *, retries: int = 5, base: float = 0.25,
                 cap: float = 8.0) -> Any:
    """Call `fn`, retrying transient failures with exponential backoff + jitter.
    Re-raises the last error if all attempts fail."""
    last: Exception | None = None
    for attempt in range(retries):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - we deliberately catch broadly here
            last = exc
            sleep = min(cap, base * (2 ** attempt))
            time.sleep(sleep * (0.5 + 0.5 * ((attempt * 1103515245 + 12345) % 1000) / 1000))
    assert last is not None
    raise last


class _RateLimiter:
    """Simple token bucket. Caps request rate well under the 500/s safe-harbor so
    we never trip the API-abuse red line. Thread-safe enough for our single loop."""
    def __init__(self, rate_per_sec: float, burst: float | None = None):
        self.rate = rate_per_sec
        self.capacity = burst if burst is not None else rate_per_sec
        self.tokens = self.capacity
        self.ts = time.monotonic()

    def acquire(self) -> None:
        now = time.monotonic()
        self.tokens = min(self.capacity, self.tokens + (now - self.ts) * self.rate)
        self.ts = now
        if self.tokens < 1.0:
            time.sleep((1.0 - self.tokens) / self.rate)
            self.tokens = 0.0
        else:
            self.tokens -= 1.0


class SyphonixClient(ExchangeClient):
    def __init__(self, base_url: str, api_key: str, timeout: float = 10.0,
                 max_requests_per_sec: float = 50.0):
        self._base = base_url.rstrip("/")
        self._key = api_key
        self._timeout = timeout
        self._seen: dict[str, Fill] = {}     # local idempotency cache
        # 50/s default is an order of magnitude under the 500/s safe harbor.
        # TODO(kickoff): confirm the venue's real limit and set this from it.
        self._limiter = _RateLimiter(max_requests_per_sec)
        self._session = requests.Session() if requests else None
        if self._session:
            self._session.headers.update({"Authorization": f"Bearer {api_key}"})

    # --- transport -------------------------------------------------------
    def _request(self, method: str, path: str, **kw) -> dict:
        if self._session is None:
            raise RuntimeError("requests not available; run in mock mode for Phase 0")

        def _do() -> dict:
            self._limiter.acquire()          # never exceed our rate cap
            r = self._session.request(
                method, f"{self._base}{path}", timeout=self._timeout, **kw
            )
            r.raise_for_status()
            return r.json()

        return with_backoff(_do)

    # --- interface -------------------------------------------------------
    def authenticate(self) -> bool:
        # TODO(kickoff): map to the real auth/ping endpoint.
        data = self._request("GET", "/v1/account")
        return bool(data)

    def get_quote(self, symbol: str) -> Quote:
        # TODO(kickoff): map symbol -> venue ticker; confirm field names.
        d = self._request("GET", f"/v1/quote/{symbol}")
        return Quote(symbol=symbol, bid=float(d["bid"]), ask=float(d["ask"]))

    def place_order(self, order: Order) -> Fill:
        if order.client_order_id in self._seen:
            return self._seen[order.client_order_id]
        # TODO(kickoff): confirm the venue honours client_order_id for idempotency;
        # if it does not, this local cache + reconciliation still prevents dupes.
        payload = {
            "clientOrderId": order.client_order_id,
            "symbol": order.symbol,
            "side": order.side.value,
            "type": order.order_type.value,
            "qty": order.qty,
            "limitPrice": order.limit_price,
        }
        d = self._request("POST", "/v1/orders", json=payload)
        fill = Fill(
            order_id=str(d.get("orderId", "")),
            client_order_id=order.client_order_id,
            symbol=order.symbol, side=order.side, qty=order.qty,
            price=float(d.get("avgPrice", 0.0)),
            status=OrderStatus(d.get("status", "new")),
        )
        self._seen[order.client_order_id] = fill
        return fill

    def cancel_order(self, client_order_id: str) -> bool:
        d = self._request("DELETE", f"/v1/orders/{client_order_id}")
        return bool(d.get("cancelled", True))

    def get_account_state(self) -> AccountState:
        # The reconciliation source of truth: always read positions from the venue.
        d = self._request("GET", "/v1/account")
        positions = {
            p["symbol"]: Position(p["symbol"], float(p["qty"]), float(p.get("avgPrice", 0.0)))
            for p in d.get("positions", [])
        }
        return AccountState(cash=float(d["cash"]), positions=positions)

    # --- reconciliation --------------------------------------------------
    def reconcile(self, expected: AccountState) -> list[str]:
        """Compare local expectation against exchange truth; return a list of
        human-readable discrepancies. Run this on a loop in the live week."""
        truth = self.get_account_state()
        issues: list[str] = []
        syms = set(expected.positions) | set(truth.positions)
        for s in syms:
            eq = expected.positions.get(s, Position(s)).qty
            tq = truth.positions.get(s, Position(s)).qty
            if abs(eq - tq) > 1e-6:
                issues.append(f"{s}: local {eq:+.4f} vs exchange {tq:+.4f}")
        return issues
