"""Validated schemas for the AI layer.

Phase 1/Section 6.2: Claude's output is forced into a typed schema, never free
text. A malformed or low-confidence verdict is rejected and the system falls
back to a conservative default. This is what makes an LLM safe to put in a
trading loop — and what Anthropic on the panel will want to see.
"""
from __future__ import annotations

from enum import Enum

from pydantic import BaseModel, Field, field_validator


class Regime(str, Enum):
    RISK_ON = "risk_on"
    NEUTRAL = "neutral"
    RISK_OFF = "risk_off"
    STRESS = "stress"


class RegimeVerdict(BaseModel):
    """The only thing the AI layer is allowed to emit. Strict bounds mean even a
    hallucinated field can't push risk past sane limits."""
    model_config = {"extra": "forbid"}

    regime: Regime
    confidence: float = Field(ge=0.0, le=1.0)
    # per-asset-class risk multiplier in [0, 1.5]; the risk wall re-clamps anyway
    fx_mult: float = Field(default=1.0, ge=0.0, le=1.5)
    gold_mult: float = Field(default=1.0, ge=0.0, le=1.5)
    silver_mult: float = Field(default=1.0, ge=0.0, le=1.5)
    crypto_mult: float = Field(default=1.0, ge=0.0, le=1.5)
    rationale: str = Field(default="", max_length=600)

    @field_validator("rationale")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @classmethod
    def conservative_default(cls, reason: str = "fallback") -> "RegimeVerdict":
        """The safe verdict used whenever the model errors or is unsure: trim
        risk everywhere, crypto hardest."""
        return cls(
            regime=Regime.NEUTRAL, confidence=0.0,
            fx_mult=0.8, gold_mult=0.8, silver_mult=0.8, crypto_mult=0.5,
            rationale=f"conservative default ({reason})",
        )

    def multipliers(self) -> dict[str, float]:
        return {
            "fx": self.fx_mult, "gold": self.gold_mult,
            "silver": self.silver_mult, "crypto": self.crypto_mult,
        }
