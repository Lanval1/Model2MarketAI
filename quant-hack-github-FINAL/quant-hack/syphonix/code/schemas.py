"""Output schemas for the five Syphonix chats.

Each agent must reply with JSON matching its schema. Paste the agent's reply into
`validate(agent, json_str)` to catch malformed or out-of-bounds outputs before
they propagate down the loop — the same "structured output, never free text"
discipline as the in-code AI layer.

    python syphonix/code/schemas.py        # self-test with the worked examples
"""
from __future__ import annotations

from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


# 1 — Market Analyst -------------------------------------------------------
class Regime(str, Enum):
    risk_on = "risk_on"; neutral = "neutral"; risk_off = "risk_off"; stress = "stress"


class ClassFloat(BaseModel):
    model_config = {"extra": "forbid"}
    fx: float; gold: float; silver: float; crypto: float


class RegimeVerdict(BaseModel):
    model_config = {"extra": "forbid"}
    regime: Regime
    confidence: float = Field(ge=0.0, le=1.0)
    volatility_state: dict[str, Literal["low", "normal", "high"]]
    budget_multiplier: ClassFloat
    catalysts: list[str] = []
    dollar_correlation_warning: bool = False
    rationale: str = Field(max_length=600)

    def clamp(self) -> "RegimeVerdict":
        for k in ("fx", "gold", "silver", "crypto"):
            v = getattr(self.budget_multiplier, k)
            setattr(self.budget_multiplier, k, max(0.0, min(1.5, v)))
        return self


# 2 — Strategy Advisor -----------------------------------------------------
class TargetBook(BaseModel):
    model_config = {"extra": "forbid"}
    targets: dict[str, float]                 # symbol -> conviction in [-1, 1]
    active_strategies: list[str]
    flat_instruments: list[str] = []
    notes: str = Field(default="", max_length=600)

    def validate_bounds(self) -> list[str]:
        bad = [s for s, v in self.targets.items() if not -1.0 <= v <= 1.0]
        return [f"{s} conviction out of [-1,1]" for s in bad]


# 3 — Risk Advisor ---------------------------------------------------------
class SizedOrder(BaseModel):
    model_config = {"extra": "forbid"}
    symbol: str
    side: Literal["buy", "sell"]
    target_notional_usd: float = Field(ge=0)
    delta_notional_usd: float
    stop_pct: float = Field(gt=0)             # exit MUST be defined (Compendium)
    take_profit_pct: float = Field(gt=0)
    strategy: str


class SizedOrders(BaseModel):
    model_config = {"extra": "forbid"}
    orders: list[SizedOrder]
    projected_gross_notional_usd: float
    projected_leverage_x: float
    projected_largest_instrument_frac: float
    projected_net_directional_frac: float
    rationale: str = Field(default="", max_length=600)

    def sanity(self, hard_max_leverage=12.0, max_single=0.40, max_dir=0.85) -> list[str]:
        out = []
        if self.projected_leverage_x > hard_max_leverage:
            out.append(f"projected leverage {self.projected_leverage_x:.1f}x > {hard_max_leverage}x")
        if self.projected_largest_instrument_frac > max_single:
            out.append(f"single-instrument {self.projected_largest_instrument_frac:.0%} > {max_single:.0%}")
        if self.projected_net_directional_frac > max_dir:
            out.append(f"net-directional {self.projected_net_directional_frac:.0%} > {max_dir:.0%}")
        return out


# 4 — Risk Guardian --------------------------------------------------------
class Ruling(BaseModel):
    model_config = {"extra": "forbid"}
    symbol: str
    decision: Literal["approve", "trim", "reject"]
    approved_notional_usd: float = Field(ge=0)
    reason: str


class GuardianRuling(BaseModel):
    model_config = {"extra": "forbid"}
    rulings: list[Ruling]
    halt_active: bool = False
    projected_leverage_x: float
    projected_margin_level: float
    verdict: str = Field(max_length=400)

    def approved(self) -> list[Ruling]:
        return [r for r in self.rulings if r.decision in ("approve", "trim")
                and r.approved_notional_usd > 0]


# 5 — Task Executor --------------------------------------------------------
class FillRecord(BaseModel):
    model_config = {"extra": "forbid"}
    symbol: str
    side: Literal["buy", "sell"]
    requested_notional_usd: float
    filled_notional_usd: float
    avg_price: float
    slippage_pips: float
    status: Literal["filled", "partial", "rejected"]
    client_order_id: str


class ExecutionReport(BaseModel):
    model_config = {"extra": "forbid"}
    fills: list[FillRecord]
    resulting_positions: dict[str, float]
    rejected_or_partial: list[str] = []
    book_reconciled: bool
    summary: str = Field(max_length=400)


# 3+4 merged — the 4-chat "Risk" chat (Advisor + Guardian in one reply) ----
class RiskOrder(BaseModel):
    model_config = {"extra": "forbid"}
    symbol: str
    side: Literal["buy", "sell"]
    approved_notional_usd: float = Field(ge=0)
    delta_notional_usd: float = 0.0
    stop_pct: float = Field(ge=0)
    take_profit_pct: float = Field(ge=0)
    decision: Literal["approve", "trim", "reject"]
    reason: str = ""


class RiskChatReply(BaseModel):
    model_config = {"extra": "forbid"}
    orders: list[RiskOrder]
    halt_active: bool = False
    projected_leverage_x: float
    projected_margin_level: float
    projected_largest_instrument_frac: float = 0.0
    projected_net_directional_frac: float = 0.0
    verdict: str = Field(max_length=400)

    def approved(self) -> list[RiskOrder]:
        return [o for o in self.orders
                if o.decision in ("approve", "trim") and o.approved_notional_usd > 0]

    def missing_stops(self) -> list[str]:
        return [o.symbol for o in self.approved() if o.stop_pct <= 0]


_SCHEMAS = {
    "market_analyst": RegimeVerdict,
    "strategy_advisor": TargetBook,
    "risk_advisor": SizedOrders,
    "risk_guardian": GuardianRuling,
    "risk": RiskChatReply,                 # the merged 4-chat Risk chat
    "task_executor": ExecutionReport,
}


def validate(agent: str, json_str: str):
    """Parse + validate an agent's JSON reply. Raises on malformed/out-of-bounds."""
    model = _SCHEMAS[agent]
    return model.model_validate_json(json_str)


if __name__ == "__main__":
    import json
    # self-test using the worked-example payloads
    samples = {
        "market_analyst": {"regime": "stress", "confidence": 0.7,
            "volatility_state": {"fx": "normal", "gold": "normal", "silver": "normal", "crypto": "high"},
            "budget_multiplier": {"fx": 0.8, "gold": 0.8, "silver": 0.8, "crypto": 0.2},
            "catalysts": ["US CPI 13:30 BST"], "dollar_correlation_warning": True,
            "rationale": "stress regime; cut crypto hardest"},
        "strategy_advisor": {"targets": {"XAUUSD": -0.6, "XAGUSD": 0.6},
            "active_strategies": ["gold_silver_ratio"], "flat_instruments": ["SOLUSD"], "notes": "fade ratio"},
        "risk_advisor": {"orders": [{"symbol": "XAUUSD", "side": "sell",
            "target_notional_usd": 220000, "delta_notional_usd": -220000,
            "stop_pct": 0.8, "take_profit_pct": 1.6, "strategy": "gold_silver_ratio"}],
            "projected_gross_notional_usd": 440000, "projected_leverage_x": 0.44,
            "projected_largest_instrument_frac": 0.5, "projected_net_directional_frac": 0.0,
            "rationale": "sized"},
        "risk_guardian": {"rulings": [{"symbol": "XAUUSD", "decision": "approve",
            "approved_notional_usd": 220000, "reason": "ok"}], "halt_active": False,
            "projected_leverage_x": 0.44, "projected_margin_level": 68.0, "verdict": "clear"},
        "task_executor": {"fills": [{"symbol": "XAUUSD", "side": "sell",
            "requested_notional_usd": 220000, "filled_notional_usd": 219800, "avg_price": 2351.2,
            "slippage_pips": 0.4, "status": "filled", "client_order_id": "c14-xauusd-01"}],
            "resulting_positions": {"XAUUSD": -93.5}, "rejected_or_partial": [],
            "book_reconciled": True, "summary": "filled"},
    }
    for agent, payload in samples.items():
        obj = validate(agent, json.dumps(payload))
        print(f"OK  {agent:<16} -> {type(obj).__name__}")
    print("all schema self-tests passed")
