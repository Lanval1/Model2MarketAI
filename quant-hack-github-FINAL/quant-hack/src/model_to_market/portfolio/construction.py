"""Portfolio construction — engineering the Sharpe.

Turns raw strategy signals into target notional positions, applying the three
levers from the plan's Section 6.3:

  1. Inverse-volatility weighting across symbols so no single instrument
     dominates portfolio risk (each contributes roughly equal risk).
  2. A portfolio-level volatility target — the lever that most directly drives
     the ranking metric. We scale the whole book up or down so its expected
     annualised volatility matches `target_annual_vol`.
  3. Per-asset-class budgets (advisory here; *enforced* hard by the risk wall).

The AI overlay's regime multipliers scale class budgets, nudging how much risk
each class takes — it never picks instruments or directions.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from model_to_market.core import AssetClass, asset_class_of
from model_to_market.signals.base import Strategy
from model_to_market.signals.history import PriceHistory

# steps per year for annualising a per-tick vol (tunable; ~minute bars over a
# 24/5–24/7 week). Only affects the scaling constant, not relative sizing.
_STEPS_PER_YEAR = 365 * 24 * 60


@dataclass
class TargetBook:
    target_notional: dict[str, float]      # symbol -> signed target $ notional
    diagnostics: dict[str, float]


class PortfolioConstructor:
    def __init__(self, strategies: list[Strategy], limits, vol_window: int = 120):
        self.strategies = strategies
        self.limits = limits
        self.vol_window = vol_window
        self._class_budget = {
            AssetClass.FX: limits.budget_fx,
            AssetClass.GOLD: limits.budget_gold,
            AssetClass.SILVER: limits.budget_silver,
            AssetClass.CRYPTO: limits.budget_crypto,
        }

    def build(self, hist: PriceHistory, equity: float,
              regime_mult: dict[AssetClass, float] | None = None) -> TargetBook:
        regime_mult = regime_mult or {ac: 1.0 for ac in AssetClass}

        # 1. aggregate strategy signals (weighted) into a net signal per symbol
        net: dict[str, float] = {}
        for strat in self.strategies:
            sig = strat.signals(hist)
            for sym, s in sig.items():
                net[sym] = net.get(sym, 0.0) + strat.base_weight * float(s)
        if not net:
            return TargetBook({}, {"reason_empty": 1.0})

        # 2. inverse-vol weight each symbol; symbols with higher realised vol get
        #    smaller notional so risk contribution is balanced
        inv_vol: dict[str, float] = {}
        for sym in net:
            v = hist.realised_vol(sym, self.vol_window)
            inv_vol[sym] = (1.0 / v) if v > 1e-9 else 0.0
        denom = sum(inv_vol.values()) or 1.0

        raw_notional: dict[str, float] = {}
        for sym, s in net.items():
            class_scale = (self._class_budget[asset_class_of(sym)]
                           * regime_mult.get(asset_class_of(sym), 1.0))
            # signed, before global vol-target scaling
            raw_notional[sym] = s * (inv_vol[sym] / denom) * class_scale * equity

        # 3. scale the whole book to the portfolio volatility target
        port_vol = self._portfolio_vol(raw_notional, hist, equity)
        target_step_vol = (self.limits.target_annual_vol
                           / np.sqrt(_STEPS_PER_YEAR))
        scale = (target_step_vol / port_vol) if port_vol > 1e-12 else 1.0
        scale = min(scale, 5.0)  # never lever the target wildly on a thin estimate

        target = {sym: n * scale for sym, n in raw_notional.items()}
        diag = {
            "gross_notional": sum(abs(v) for v in target.values()),
            "vol_scale": scale,
            "est_port_step_vol": port_vol * scale,
            "n_symbols": float(len(target)),
        }
        return TargetBook(target, diag)

    def _portfolio_vol(self, notional: dict[str, float], hist: PriceHistory,
                       equity: float) -> float:
        """Crude portfolio vol estimate using each symbol's realised vol and the
        empirical correlation of recent returns. Good enough to set the scale."""
        syms = [s for s in notional if hist.ready(s, self.vol_window)]
        if not syms or equity <= 0:
            return 0.0
        w = np.array([notional[s] / equity for s in syms])
        rets = []
        L = min(len(hist.returns(s)) for s in syms)
        if L < 5:
            vols = np.array([hist.realised_vol(s, self.vol_window) for s in syms])
            return float(np.sqrt(np.sum((w * vols) ** 2)))
        for s in syms:
            rets.append(hist.returns(s)[-L:])
        R = np.vstack(rets)
        cov = np.cov(R)
        if cov.ndim == 0:
            cov = cov.reshape(1, 1)
        var = float(w @ cov @ w)
        return float(np.sqrt(max(var, 0.0)))
