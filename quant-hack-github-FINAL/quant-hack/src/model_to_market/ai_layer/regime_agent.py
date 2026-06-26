"""The Claude risk-governor agent.

Runs on a loop (every `regime_loop_minutes`) and answers one question: given
recent market behaviour, how much risk should each asset class be allowed to
take right now? It returns a validated `RegimeVerdict`; the deterministic risk
wall applies it as budget multipliers. The agent NEVER places an order.

Three properties make it safe and demo-worthy:
  * structured output (Pydantic) — never free text reaches the risk layer
  * fail-safe — any error, timeout, or low confidence -> conservative default
  * fully logged — every verdict is recorded for the finals "hero slide"

If the Anthropic SDK / key is absent (Phase 0), it transparently uses a
deterministic heuristic so the whole system still runs and is testable.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

import numpy as np

from model_to_market.ai_layer.schemas import Regime, RegimeVerdict
from model_to_market.core import AssetClass
from model_to_market.signals.history import PriceHistory

_SYSTEM = (
    "You are a risk-allocation governor for an autonomous trading system in a "
    "Sharpe-ranked tournament across FX, gold, silver and crypto. You do NOT "
    "choose trades or directions. You only decide how much risk budget each "
    "asset class should be allowed, by returning multipliers in [0,1.5]. Favour "
    "capital preservation: scale risk DOWN in volatile / risk-off / stressed "
    "regimes (crypto hardest), and only modestly UP in calm regimes. Respond "
    "with ONLY a JSON object matching the required schema, no prose."
)


@dataclass
class RegimeFeatures:
    """Compact, model-readable summary of recent market state."""
    realised_vol: dict[str, float]
    short_returns: dict[str, float]
    crypto_vol_ratio: float  # crypto vol relative to its own typical level

    def to_prompt(self) -> str:
        return json.dumps({
            "realised_vol": {k: round(v, 6) for k, v in self.realised_vol.items()},
            "recent_return": {k: round(v, 5) for k, v in self.short_returns.items()},
            "crypto_vol_ratio": round(self.crypto_vol_ratio, 3),
        })


def extract_features(hist: PriceHistory, symbols: list[str]) -> RegimeFeatures:
    rv, sr = {}, {}
    for s in symbols:
        rv[s] = hist.realised_vol(s, 100)
        r = hist.returns(s)
        sr[s] = float(np.sum(r[-20:])) if r.size else 0.0
    crypto_now = np.mean([rv.get("BTCUSD", 0), rv.get("ETHUSD", 0)])
    crypto_ratio = crypto_now / 0.012 if crypto_now else 1.0  # vs seed crypto vol
    return RegimeFeatures(rv, sr, float(crypto_ratio))


class RegimeAgent:
    def __init__(self, settings, logger=None):
        self.settings = settings
        self.log = logger
        self._client = self._maybe_client()

    def _maybe_client(self):
        if not self.settings.anthropic_api_key:
            return None
        try:
            import anthropic
            return anthropic.Anthropic(api_key=self.settings.anthropic_api_key)
        except Exception:
            return None

    # --- main entry ------------------------------------------------------
    def assess(self, hist: PriceHistory, symbols: list[str]) -> RegimeVerdict:
        feats = extract_features(hist, symbols)
        try:
            verdict = (self._assess_with_claude(feats)
                       if self._client else self._assess_heuristic(feats))
        except Exception as exc:  # any failure -> safe default
            verdict = RegimeVerdict.conservative_default(f"error:{type(exc).__name__}")

        # Low-confidence verdicts are downgraded to the conservative default.
        if verdict.confidence < 0.25:
            verdict = RegimeVerdict.conservative_default("low_confidence")

        if self.log:
            self.log.regime(verdict, feats.to_prompt())
        return verdict

    # --- Claude path -----------------------------------------------------
    def _assess_with_claude(self, feats: RegimeFeatures) -> RegimeVerdict:
        schema_hint = (
            '{"regime":"risk_on|neutral|risk_off|stress","confidence":0..1,'
            '"fx_mult":0..1.5,"gold_mult":0..1.5,"silver_mult":0..1.5,'
            '"crypto_mult":0..1.5,"rationale":"short"}'
        )
        msg = self._client.messages.create(
            model=self.settings.anthropic_model,
            max_tokens=400,
            system=_SYSTEM,
            messages=[{
                "role": "user",
                "content": (
                    f"Market features:\n{feats.to_prompt()}\n\n"
                    f"Return ONLY JSON matching: {schema_hint}"
                ),
            }],
        )
        text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text")
        data = json.loads(_extract_json(text))
        return RegimeVerdict.model_validate(data)  # raises if invalid -> caught above

    # --- deterministic fallback (Phase 0, or no key) ---------------------
    def _assess_heuristic(self, feats: RegimeFeatures) -> RegimeVerdict:
        """Transparent rule-of-thumb so the system runs without the API. Higher
        realised vol -> lower risk budgets, crypto most sensitive."""
        cr = feats.crypto_vol_ratio
        if cr >= 2.5:
            regime, base, cmult = Regime.STRESS, 0.5, 0.2
        elif cr >= 1.5:
            regime, base, cmult = Regime.RISK_OFF, 0.75, 0.4
        elif cr <= 0.7:
            regime, base, cmult = Regime.RISK_ON, 1.15, 0.8
        else:
            regime, base, cmult = Regime.NEUTRAL, 1.0, 0.6
        return RegimeVerdict(
            regime=regime, confidence=0.6,
            fx_mult=base, gold_mult=base, silver_mult=base, crypto_mult=cmult,
            rationale=f"heuristic: crypto_vol_ratio={cr:.2f}",
        )


def _extract_json(text: str) -> str:
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1 or end < start:
        raise ValueError("no JSON object in model output")
    return text[start:end + 1]
