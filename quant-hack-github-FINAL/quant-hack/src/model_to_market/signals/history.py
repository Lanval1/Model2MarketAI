"""Rolling market-data history.

A thin buffer of recent mid prices per symbol, with helpers for returns and
realised volatility. Strategies read from it; they never call the exchange
directly. Bounded length keeps memory flat through the five-day live week.
"""
from __future__ import annotations

from collections import deque

import numpy as np


class PriceHistory:
    def __init__(self, maxlen: int = 2000):
        self._maxlen = maxlen
        self._mids: dict[str, deque[float]] = {}

    def update(self, marks: dict[str, float]) -> None:
        for sym, px in marks.items():
            if px is None or px != px or px <= 0:  # skip None / NaN / non-positive
                continue
            self._mids.setdefault(sym, deque(maxlen=self._maxlen)).append(float(px))

    def series(self, symbol: str) -> np.ndarray:
        return np.asarray(self._mids.get(symbol, ()), dtype=float)

    def last(self, symbol: str) -> float | None:
        d = self._mids.get(symbol)
        return d[-1] if d else None

    def returns(self, symbol: str) -> np.ndarray:
        s = self.series(symbol)
        if s.size < 2:
            return np.empty(0)
        return np.diff(np.log(s))

    def realised_vol(self, symbol: str, window: int = 100) -> float:
        r = self.returns(symbol)
        if r.size == 0:
            return 0.0
        return float(np.std(r[-window:], ddof=0))

    def ready(self, symbol: str, n: int) -> bool:
        return len(self._mids.get(symbol, ())) >= n
