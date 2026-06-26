"""Execution layer: one interface, two implementations (mock / live)."""
from model_to_market.execution.base import ExchangeClient
from model_to_market.execution.mock import MockExchangeClient


def make_client(settings, venue_state_path=None) -> ExchangeClient:
    """Return the client for the configured mode. Phase 0 -> mock; live week ->
    Syphonix. This is the single swap-point the whole plan is built around.

    For the mock, an optional `venue_state_path` makes the simulated venue
    persistent, so crash-recovery testing can model an exchange that survives
    the bot restarting."""
    if settings.mode == "live":
        from model_to_market.execution.syphonix import SyphonixClient
        return SyphonixClient(settings.syphonix_base_url, settings.syphonix_api_key)
    return MockExchangeClient(starting_capital=settings.starting_capital,
                              state_path=venue_state_path)


__all__ = ["ExchangeClient", "MockExchangeClient", "make_client"]
