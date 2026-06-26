"""Crypto relative-value (BTC vs ETH) — the SATELLITE book.

From the plan's Section 6: "small, vol-scaled. A BTC/ETH relative leg ... this is
where the variance lives — keep its risk budget to ~15–20% maximum." We trade
the *spread* between BTC and ETH returns rather than outright direction, which is
far less explosive than a leveraged directional crypto bet (the failure mode that
self-eliminates half the field).

Signal: z-score of the recent BTC-minus-ETH cumulative return. If BTC has run
ahead of ETH, fade it (short BTC / long ETH) expecting partial convergence. The
risk wall independently caps crypto gross at the configured budget, so even a
wrong signal here cannot dominate the book.
"""
from __future__ import annotations

import numpy as np

from model_to_market.signals.base import Strategy
from model_to_market.signals.history import PriceHistory


class CryptoRelativeValue(Strategy):
    name = "crypto_btc_eth_relval"
    base_weight = 0.5  # satellite: smaller nominal weight than the core books

    def __init__(self, window: int = 180, entry_z: float = 1.0, max_z: float = 3.0):
        self.window = window
        self.entry_z = entry_z
        self.max_z = max_z

    def signals(self, hist: PriceHistory) -> dict[str, float]:
        if not (hist.ready("BTCUSD", self.window) and hist.ready("ETHUSD", self.window)):
            return {}
        btc = hist.series("BTCUSD")[-self.window:]
        eth = hist.series("ETHUSD")[-self.window:]
        n = min(len(btc), len(eth))
        # cumulative log-return spread, normalised to a base of 0 at window start
        rb = np.log(btc[-n:] / btc[-n])
        re = np.log(eth[-n:] / eth[-n])
        spread = rb - re
        mu, sd = float(np.mean(spread)), float(np.std(spread))
        if sd <= 0:
            return {}
        z = (spread[-1] - mu) / sd
        if abs(z) < self.entry_z:
            return {}
        intensity = self._clip(z / self.max_z)  # +ve: BTC ran ahead -> fade BTC
        return {"BTCUSD": -intensity, "ETHUSD": +intensity}
