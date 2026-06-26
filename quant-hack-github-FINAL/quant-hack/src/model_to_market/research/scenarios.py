"""Research scenario generator.

Phase 2 is judged on *simulated* Sharpe and turnover, so the simulator must
contain the structures our strategies are designed to harvest — and a pure-noise
control where they should earn nothing (the honesty check against spurious edge).

Each scenario returns a price matrix {symbol: np.ndarray[T]} for the full
universe. Structures are deliberately simple and parameterised, not tuned to
flatter the strategies:

  noise            every symbol is an independent geometric random walk (control)
  mean_revert_metals  gold & silver share a factor; their *ratio* mean-reverts (OU)
  trend_fx         FX pairs follow persistent, regime-switching drifts (momentum)
  coint_crypto     BTC & ETH are cointegrated; their spread mean-reverts
  stress           mid-path crypto volatility shock (to exercise the AI overlay)
  mixed            all of the above structures present at once (realistic book)

Reproducible: same (scenario, seed) -> same paths.
"""
from __future__ import annotations

import numpy as np

from model_to_market.core import AssetClass, UNIVERSE, asset_class_of

BASE_PX = {
    "EURUSD": 1.10, "GBPUSD": 1.27, "USDJPY": 156.0, "AUDUSD": 0.66, "USDCAD": 1.36,
    "EURCHF": 0.94, "EURGBP": 0.85, "USDCHF": 0.89,
    "XAUUSD": 2350.0, "XAGUSD": 30.0,
    "BTCUSD": 68000.0, "ETHUSD": 3600.0, "SOLUSD": 150.0, "XRPUSD": 0.60, "BARUSD": 5.0,
}
STEP_VOL = {  # per-step stdev (fraction of price), realistic relative magnitudes
    AssetClass.FX: 0.0006, AssetClass.GOLD: 0.0015,
    AssetClass.SILVER: 0.0025, AssetClass.CRYPTO: 0.012,
}
SCENARIOS = ["noise", "mean_revert_metals", "trend_fx", "coint_crypto",
             "stress", "mixed"]


def _gbm(base: float, vol: float, T: int, rng: np.random.Generator,
         drift: np.ndarray | None = None) -> np.ndarray:
    shocks = rng.normal(0.0, vol, size=T)
    if drift is not None:
        shocks = shocks + drift
    return base * np.exp(np.cumsum(shocks))


def _ou(T: int, rng: np.random.Generator, theta: float = 0.05,
        sigma: float = 0.02) -> np.ndarray:
    """Ornstein-Uhlenbeck around 0 (mean-reverting log-spread)."""
    x = np.zeros(T)
    for t in range(1, T):
        x[t] = x[t - 1] - theta * x[t - 1] + rng.normal(0.0, sigma)
    return x


def _regime_drift(T: int, rng: np.random.Generator, persist: float = 0.985,
                  strength: float = 0.0004) -> np.ndarray:
    """Slowly switching drift: a persistent trend that occasionally flips —
    the structure time-series momentum is designed to capture."""
    d = np.zeros(T)
    state = rng.choice([-1.0, 1.0])
    for t in range(T):
        if rng.random() > persist:
            state = -state
        d[t] = state * strength
    return d


def generate(scenario: str, T: int = 1300, seed: int = 0) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    px: dict[str, np.ndarray] = {}

    # default: independent random walks for everything
    for sym in UNIVERSE:
        px[sym] = _gbm(BASE_PX[sym], STEP_VOL[asset_class_of(sym)], T, rng)

    if scenario in ("mean_revert_metals", "mixed"):
        # gold & silver share a common factor; ratio reverts via an OU log-spread
        common = np.cumsum(rng.normal(0, STEP_VOL[AssetClass.GOLD], T))
        spread = _ou(T, rng, theta=0.06, sigma=0.012)   # mean-reverting
        px["XAUUSD"] = BASE_PX["XAUUSD"] * np.exp(common + spread / 2)
        px["XAGUSD"] = BASE_PX["XAGUSD"] * np.exp(common * 1.4 - spread / 2)

    if scenario in ("trend_fx", "mixed"):
        for sym in (s for s, a in UNIVERSE.items() if a == AssetClass.FX):
            drift = _regime_drift(T, rng)
            px[sym] = _gbm(BASE_PX[sym], STEP_VOL[AssetClass.FX] * 0.8, T, rng, drift)

    if scenario in ("coint_crypto", "mixed"):
        common = np.cumsum(rng.normal(0, STEP_VOL[AssetClass.CRYPTO], T))
        spread = _ou(T, rng, theta=0.05, sigma=0.03)
        px["BTCUSD"] = BASE_PX["BTCUSD"] * np.exp(common + spread / 2)
        px["ETHUSD"] = BASE_PX["ETHUSD"] * np.exp(common * 1.1 - spread / 2)

    if scenario == "stress":
        # calm metals that revert, plus a crypto volatility shock mid-path
        common = np.cumsum(rng.normal(0, STEP_VOL[AssetClass.GOLD], T))
        spread = _ou(T, rng, theta=0.06, sigma=0.012)
        px["XAUUSD"] = BASE_PX["XAUUSD"] * np.exp(common + spread / 2)
        px["XAGUSD"] = BASE_PX["XAGUSD"] * np.exp(common * 1.4 - spread / 2)
        vol = np.full(T, STEP_VOL[AssetClass.CRYPTO])
        shock_start, shock_end = int(T * 0.45), int(T * 0.65)
        vol[shock_start:shock_end] *= 4.0      # volatility spike window
        for sym in ("BTCUSD", "ETHUSD"):
            shocks = rng.normal(0, 1, T) * vol
            px[sym] = BASE_PX[sym] * np.exp(np.cumsum(shocks))

    return px


def stress_window(T: int) -> tuple[int, int]:
    return int(T * 0.45), int(T * 0.65)
