"""Per-cycle briefing generator.

Produces the data packet you paste into the chats each cycle, computed by the SAME
engine the strategy is built on — so the agents reason over exactly the numbers the
code would. Three sections:

  [MARKET]  -> Market Analyst   (realised vol per instrument, gold/silver z,
                                 BTC/ETH spread z, crypto vol ratio)
  [SIGNALS] -> Strategy Advisor (each strategy's raw conviction per instrument)
  [SIZING]  -> Risk Advisor     (inverse-vol + vol-target notionals at given equity)

In LIVE use, feed real platform prices into the PriceHistory (one update per tick
or per bar) instead of the demo mock feed; everything downstream is identical.

    PYTHONPATH=src:. python syphonix/code/briefing.py
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from config.settings import get_settings  # noqa: E402
from model_to_market.ai_layer.regime_agent import extract_features  # noqa: E402
from model_to_market.core import AssetClass, UNIVERSE, asset_class_of  # noqa: E402
from model_to_market.portfolio.construction import PortfolioConstructor  # noqa: E402
from model_to_market.signals.crypto_relval import CryptoRelativeValue  # noqa: E402
from model_to_market.signals.fx_momentum import FXMomentum  # noqa: E402
from model_to_market.signals.gold_silver_ratio import GoldSilverRatioReversion  # noqa: E402
from model_to_market.signals.history import PriceHistory  # noqa: E402


def build_packet(hist: PriceHistory, equity: float,
                 regime_mult: dict[AssetClass, float] | None = None) -> str:
    s = get_settings()
    syms = list(UNIVERSE.keys())
    lines = []

    # [MARKET] ----------------------------------------------------------
    lines.append("[MARKET]  (for the Market Analyst)")
    feats = extract_features(hist, syms)
    lines.append(f"  crypto_vol_ratio (vs calm): {feats.crypto_vol_ratio:.2f}  "
                 f"-> {'STRESS' if feats.crypto_vol_ratio>=2.5 else 'risk_off' if feats.crypto_vol_ratio>=1.5 else 'risk_on' if feats.crypto_vol_ratio<=0.7 else 'neutral'} hint")
    if hist.ready("XAUUSD", 240) and hist.ready("XAGUSD", 240):
        g = hist.series("XAUUSD")[-240:]; sv = hist.series("XAGUSD")[-240:]
        n = min(len(g), len(sv)); ratio = g[-n:] / sv[-n:]
        z = (ratio[-1] - ratio.mean()) / (ratio.std() or 1)
        lines.append(f"  gold/silver ratio: {ratio[-1]:.2f}  z-score: {z:+.2f}")
    if hist.ready("BTCUSD", 180) and hist.ready("ETHUSD", 180):
        b = np.log(hist.series("BTCUSD")[-180:] / hist.series("BTCUSD")[-180])
        e = np.log(hist.series("ETHUSD")[-180:] / hist.series("ETHUSD")[-180])
        sp = b - e; z = (sp[-1] - sp.mean()) / (sp.std() or 1)
        lines.append(f"  BTC-ETH spread z-score: {z:+.2f}")
    lines.append("  realised vol (per-step) by instrument:")
    for ac in (AssetClass.FX, AssetClass.GOLD, AssetClass.SILVER, AssetClass.CRYPTO):
        row = [f"{s_}={hist.realised_vol(s_,100):.5f}" for s_ in syms if asset_class_of(s_) == ac]
        lines.append(f"    {ac.value:<7}: " + "  ".join(row))

    # [SIGNALS] ---------------------------------------------------------
    lines.append("\n[SIGNALS]  (for the Strategy Advisor; conviction in [-1,1])")
    for strat in (GoldSilverRatioReversion(), FXMomentum(), CryptoRelativeValue()):
        sig = strat.signals(hist)
        if sig:
            lines.append(f"  {strat.name}: " +
                         ", ".join(f"{k} {v:+.2f}" for k, v in sig.items()))
        else:
            lines.append(f"  {strat.name}: (no signal / inside no-trade band)")

    # [SIZING] ----------------------------------------------------------
    lines.append("\n[SIZING]  (for the Risk Advisor; inverse-vol + vol-target notionals)")
    constructor = PortfolioConstructor(
        [GoldSilverRatioReversion(), FXMomentum(), CryptoRelativeValue()], s.risk)
    book = constructor.build(hist, equity, regime_mult)
    if book.target_notional:
        for sym, notional in sorted(book.target_notional.items(),
                                    key=lambda kv: -abs(kv[1])):
            side = "buy" if notional > 0 else "sell"
            lines.append(f"  {sym:<7} {side:<4} target_notional ${abs(notional):,.0f}")
        lines.append(f"  gross ${book.diagnostics.get('gross_notional',0):,.0f}  "
                     f"leverage {book.diagnostics.get('gross_notional',0)/equity:.2f}x  "
                     f"vol_scale {book.diagnostics.get('vol_scale',0):.2f}")
    else:
        lines.append("  (no targets this cycle)")
    return "\n".join(lines)


def _demo_packet() -> str:
    """Build a representative packet from the mock feed (for testing the format)."""
    from model_to_market.execution.mock import MockExchangeClient
    c = MockExchangeClient(seed=11); c.authenticate()
    hist = PriceHistory()
    for _ in range(320):
        c.step(); hist.update(c.get_marks(list(UNIVERSE.keys())))
    return build_packet(hist, equity=1_020_000.0,
                        regime_mult={AssetClass.CRYPTO: 0.2, AssetClass.FX: 0.8,
                                     AssetClass.GOLD: 0.8, AssetClass.SILVER: 0.8})


if __name__ == "__main__":
    print("=" * 70)
    print("CYCLE BRIEFING PACKET  (paste the relevant section into each chat)")
    print("=" * 70)
    print(_demo_packet())
