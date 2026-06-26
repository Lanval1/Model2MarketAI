"""Cross-asset FX time-series momentum — the CORE diversified book.

From the Compendium (Part II) and the plan's Section 6: time-series momentum at
several horizons across FX pairs, each position later volatility-targeted so it
contributes equal risk. Diversification across many lowly-correlated pairs is
"effectively free Sharpe".

Signal: average the sign-and-scale of returns over several lookbacks per pair.
A pair trending up across horizons -> long; trending down -> short. Magnitude is
the agreement across horizons, squashed to [-1, 1]. Vol-scaling happens in the
portfolio layer, so here we only express direction and conviction.
"""
from __future__ import annotations

import numpy as np

from model_to_market.core import AssetClass, UNIVERSE
from model_to_market.signals.base import Strategy
from model_to_market.signals.history import PriceHistory

_FX = [s for s, ac in UNIVERSE.items() if ac == AssetClass.FX]


class FXMomentum(Strategy):
    name = "fx_timeseries_momentum"
    base_weight = 1.0

    def __init__(self, lookbacks: tuple[int, ...] = (20, 60, 120), scale: float = 1.5):
        self.lookbacks = lookbacks
        self.scale = scale

    def signals(self, hist: PriceHistory) -> dict[str, float]:
        out: dict[str, float] = {}
        need = max(self.lookbacks) + 1
        for sym in _FX:
            if not hist.ready(sym, need):
                continue
            s = hist.series(sym)
            votes = []
            for lb in self.lookbacks:
                past, now = s[-lb - 1], s[-1]
                if past <= 0:
                    continue
                ret = np.log(now / past)
                # normalise each horizon's return by its own realised vol so
                # horizons are comparable before averaging
                vol = hist.realised_vol(sym, window=lb) * np.sqrt(lb) or 1e-9
                votes.append(np.tanh(self.scale * ret / vol))
            if votes:
                out[sym] = self._clip(float(np.mean(votes)))
        return out
