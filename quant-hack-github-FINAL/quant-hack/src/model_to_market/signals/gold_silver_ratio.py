"""Gold/silver ratio mean-reversion — the CORE, market-neutral book.

From the Compendium (Part IV): the gold/silver ratio = gold price / silver price.
It is well studied and mean-reverts on short horizons. When the ratio stretches
far from its recent mean we fade the move: short the rich metal, long the cheap
one — a dollar-neutral pair that earns from convergence, not direction. Exactly
the low-volatility, uncorrelated return a Sharpe ranking rewards.

Signal construction: z-score of the ratio vs a rolling window. A high positive
z (gold expensive vs silver) -> short XAUUSD, long XAGUSD, and vice versa. The
z-score is squashed to [-1, 1] and zeroed inside a small band to avoid churning
on noise.
"""
from __future__ import annotations

import numpy as np

from model_to_market.signals.base import Strategy
from model_to_market.signals.history import PriceHistory


class GoldSilverRatioReversion(Strategy):
    name = "gold_silver_ratio_reversion"
    base_weight = 1.0

    def __init__(self, window: int = 240, entry_z: float = 1.0, max_z: float = 3.0):
        self.window = window
        self.entry_z = entry_z
        self.max_z = max_z

    def signals(self, hist: PriceHistory) -> dict[str, float]:
        if not (hist.ready("XAUUSD", self.window) and hist.ready("XAGUSD", self.window)):
            return {}
        gold = hist.series("XAUUSD")[-self.window:]
        silver = hist.series("XAGUSD")[-self.window:]
        n = min(len(gold), len(silver))
        ratio = gold[-n:] / silver[-n:]
        mu, sd = float(np.mean(ratio)), float(np.std(ratio))
        if sd <= 0:
            return {}
        z = (ratio[-1] - mu) / sd
        if abs(z) < self.entry_z:
            return {}  # inside the no-trade band
        intensity = self._clip(z / self.max_z)  # +ve: gold rich -> fade
        # Fade the ratio: short gold / long silver when gold is rich.
        return {"XAUUSD": -intensity, "XAGUSD": +intensity}
