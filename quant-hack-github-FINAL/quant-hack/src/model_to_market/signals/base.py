"""Strategy interface.

A strategy is a pure function from price history to a dict of *raw signals* —
one number per symbol in roughly [-1, +1], where the sign is desired direction
and the magnitude is conviction. Strategies do NOT size positions and do NOT
place orders; the portfolio layer vol-scales signals into target notionals and
the risk wall gates the resulting orders. This separation is what lets us reason
about (and pitch) risk independently of alpha.
"""
from __future__ import annotations

from abc import ABC, abstractmethod

from model_to_market.signals.history import PriceHistory


class Strategy(ABC):
    name: str = "strategy"
    #: nominal share of risk this strategy should receive before inverse-vol
    #: weighting; the AI overlay can scale the whole book but not reorder it.
    base_weight: float = 1.0

    @abstractmethod
    def signals(self, hist: PriceHistory) -> dict[str, float]:
        """Return {symbol: signal in [-1, 1]}. Empty dict = no opinion yet."""

    @staticmethod
    def _clip(x: float, lo: float = -1.0, hi: float = 1.0) -> float:
        return max(lo, min(hi, x))
