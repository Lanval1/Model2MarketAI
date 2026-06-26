"""The risk wall.

Phase 1.5.2: a hard layer that sits between strategy and execution. No order
reaches the exchange without passing it. Even if the AI layer or a strategy
returns nonsense, this deterministic gate keeps the system safe. It is the
single most important component for "survive first, optimise second" — and the
first thing to show Optiver in the finals.

The golden rule from the architecture: Claude never fires an order directly; it
only modulates risk budgets. Orders flow strategy -> RiskWall -> exchange.
"""
from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path

from model_to_market.core import (
    AccountState, AssetClass, MAX_LEVERAGE, Order, Side, asset_class_of,
)


class RejectReason(str, Enum):
    OK = "ok"
    POSITION_CAP = "position_cap_exceeded"
    GROSS_CAP = "gross_exposure_cap_exceeded"
    ASSET_BUDGET = "asset_class_budget_exceeded"
    HALTED = "trading_halted_drawdown"
    BAD_INPUT = "bad_or_nonfinite_input"
    LEVERAGE_CAP = "hard_leverage_cap_exceeded"
    MARGIN_SAFETY = "margin_level_safety"
    CONCENTRATION = "single_instrument_concentration"
    DIRECTIONAL = "net_directional_concentration"


@dataclass
class RiskDecision:
    approved: bool
    reason: RejectReason
    detail: str = ""


@dataclass
class RiskState:
    halted_until: float = 0.0
    peak_equity: float = 0.0
    last_equity: float = 0.0
    # AI-modulated multipliers per asset class (1.0 = neutral). Bounded on apply.
    budget_mult: dict[AssetClass, float] = field(default_factory=lambda: {
        ac: 1.0 for ac in AssetClass
    })


class RiskWall:
    """Stateful gate. Construct once; call `check()` for every order and
    `update_equity()` on every account refresh."""

    def __init__(self, limits, *, clock=time.time, state_path=None):
        self._lim = limits
        self._clock = clock
        self.state = RiskState()
        self._state_path = Path(state_path) if state_path else None
        if self._state_path and self._state_path.exists():
            self.load_state()
        self._base_budget = {
            AssetClass.FX: limits.budget_fx,
            AssetClass.GOLD: limits.budget_gold,
            AssetClass.SILVER: limits.budget_silver,
            AssetClass.CRYPTO: limits.budget_crypto,
        }

    # --- persistence (so a crash never resets the drawdown breaker) ------
    def save_state(self) -> None:
        if not self._state_path:
            return
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        blob = {
            "halted_until": self.state.halted_until,
            "peak_equity": self.state.peak_equity,
            "last_equity": self.state.last_equity,
            "budget_mult": {ac.value: m for ac, m in self.state.budget_mult.items()},
        }
        tmp = self._state_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(blob))
        tmp.replace(self._state_path)

    def load_state(self) -> None:
        blob = json.loads(self._state_path.read_text())
        self.import_state(blob)

    def export_state(self) -> dict:
        """Plain-dict snapshot of risk-critical state for the runner checkpoint."""
        return {
            "halted_until": self.state.halted_until,
            "peak_equity": self.state.peak_equity,
            "last_equity": self.state.last_equity,
            "budget_mult": {ac.value: m for ac, m in self.state.budget_mult.items()},
        }

    def import_state(self, blob: dict) -> None:
        """Restore from a snapshot dict (used on crash recovery). Missing keys
        keep their defaults so a partial checkpoint can never crash boot."""
        self.state.halted_until = blob.get("halted_until", 0.0)
        self.state.peak_equity = blob.get("peak_equity", 0.0)
        self.state.last_equity = blob.get("last_equity", 0.0)
        for k, v in blob.get("budget_mult", {}).items():
            try:
                self.state.budget_mult[AssetClass(k)] = float(v)
            except (ValueError, KeyError):
                continue

    # --- AI governance (budgets only, never orders) ----------------------
    def apply_regime_multipliers(self, mult: dict[AssetClass, float]) -> None:
        """Claude's risk governor modulates how much risk each class may use.
        Multipliers are clamped to [0, 1.5] so a bad model call can only ever
        de-risk meaningfully or mildly add — never blow the budget open."""
        for ac, m in mult.items():
            self.state.budget_mult[ac] = max(0.0, min(1.5, float(m)))

    def effective_budget(self, ac: AssetClass) -> float:
        return self._base_budget[ac] * self.state.budget_mult.get(ac, 1.0)

    # --- drawdown circuit breaker ---------------------------------------
    def update_equity(self, equity: float) -> bool:
        """Feed current equity. Returns True if a fresh halt was triggered."""
        self.state.last_equity = equity
        self.state.peak_equity = max(self.state.peak_equity, equity)
        if self.state.peak_equity <= 0:
            return False
        dd = 1.0 - equity / self.state.peak_equity
        if dd >= self._lim.daily_drawdown_halt and not self.is_halted():
            self.state.halted_until = self._clock() + self._lim.cooldown_minutes * 60
            return True
        return False

    def is_halted(self) -> bool:
        return self._clock() < self.state.halted_until

    # --- the gate --------------------------------------------------------
    def check(self, order: Order, account: AccountState,
              marks: dict[str, float]) -> RiskDecision:
        """Approve or reject a single order. Pure function of inputs + state."""
        # 0. sanity: reject non-finite / non-positive size or missing mark
        if not _finite(order.qty) or order.qty <= 0:
            return RiskDecision(False, RejectReason.BAD_INPUT, f"qty={order.qty}")
        mark = marks.get(order.symbol)
        if mark is None or not _finite(mark) or mark <= 0:
            return RiskDecision(False, RejectReason.BAD_INPUT, f"mark={mark}")

        # 1. drawdown halt — nothing trades while halted
        if self.is_halted():
            return RiskDecision(False, RejectReason.HALTED,
                                f"halted for {int(self.state.halted_until - self._clock())}s")

        equity = account.equity(marks) or self.state.last_equity
        if equity <= 0:
            return RiskDecision(False, RejectReason.BAD_INPUT, "non-positive equity")

        order_notional = order.qty * mark
        signed = order_notional if order.side == Side.BUY else -order_notional

        # 2. per-position cap (projected)
        cur = account.positions.get(order.symbol)
        cur_notional = (cur.qty * mark) if cur else 0.0
        proj_notional = abs(cur_notional + signed)
        if proj_notional > self._lim.max_position_pct_equity * equity + 1e-6:
            return RiskDecision(False, RejectReason.POSITION_CAP,
                                f"{order.symbol} projected {proj_notional:.0f} > "
                                f"{self._lim.max_position_pct_equity:.0%} equity")

        # 3. gross exposure cap (projected)
        proj_gross = _projected_gross(account, marks, order.symbol, signed)
        if proj_gross > self._lim.max_gross_exposure_mult * equity + 1e-6:
            return RiskDecision(False, RejectReason.GROSS_CAP,
                                f"gross {proj_gross:.0f} > "
                                f"{self._lim.max_gross_exposure_mult:.1f}x equity")

        # 4. per-asset-class budget (projected gross within the class)
        ac = asset_class_of(order.symbol)
        proj_class_gross = _projected_class_gross(account, marks, ac, order.symbol, signed)
        class_cap = self.effective_budget(ac) * self._lim.max_gross_exposure_mult * equity
        if proj_class_gross > class_cap + 1e-6:
            return RiskDecision(False, RejectReason.ASSET_BUDGET,
                                f"{ac.value} gross {proj_class_gross:.0f} > budget {class_cap:.0f}")

        # 5. HARD leverage ceiling (absolute, far below the 28x discipline line and
        #    the margin that could ever stop-out → eliminate us)
        hard_lev = getattr(self._lim, "hard_max_leverage", self._lim.max_gross_exposure_mult)
        if proj_gross > hard_lev * equity + 1e-6:
            return RiskDecision(False, RejectReason.LEVERAGE_CAP,
                                f"proj leverage {proj_gross/equity:.1f}x > hard cap {hard_lev:.0f}x")

        # 6. margin-level safety: never let used margin push the margin level toward
        #    the 30% stop-out. Reject opens that would breach the configured buffer.
        max_lev = MAX_LEVERAGE
        proj_used_margin = proj_gross / max_lev
        proj_margin_level = (equity / proj_used_margin) if proj_used_margin > 0 else float("inf")
        if proj_margin_level < getattr(self._lim, "min_margin_level", 0.0):
            return RiskDecision(False, RejectReason.MARGIN_SAFETY,
                                f"proj margin level {proj_margin_level:.2f} < "
                                f"{self._lim.min_margin_level:.2f}")

        # NOTE: single-instrument and net-directional concentration are STEADY-STATE,
        # duration-based rules (>90% / >95% for ≥30 min). Enforcing them per isolated
        # order would block bootstrapping a diversified book (the first order is always
        # 100% of gross). They are instead enforced by the portfolio (which diversifies)
        # and monitored continuously via concentration_breaches() below.
        return RiskDecision(True, RejectReason.OK)

    # --- steady-state concentration monitor (competition Risk-Discipline rules) ---
    def concentration_breaches(self, account: AccountState,
                               marks: dict[str, float]) -> list[str]:
        """Return human-readable breaches of the single-instrument / net-directional
        / leverage / margin caps for the CURRENT book. The runner calls this each
        cycle and de-risks before any 30-minute violation clock can start."""
        out: list[str] = []
        si = account.largest_instrument_share(marks)
        if si > getattr(self._lim, "max_single_instrument_frac", 1.0):
            out.append(f"single-instrument {si:.0%} > {self._lim.max_single_instrument_frac:.0%}")
        nd = account.net_directional_exposure(marks)
        if nd > getattr(self._lim, "max_net_directional_frac", 1.0):
            out.append(f"net-directional {nd:.0%} > {self._lim.max_net_directional_frac:.0%}")
        lev = account.leverage(marks)
        if lev > getattr(self._lim, "hard_max_leverage", 1e9):
            out.append(f"leverage {lev:.1f}x > {self._lim.hard_max_leverage:.0f}x")
        ml = account.margin_level(marks)
        if ml < getattr(self._lim, "min_margin_level", 0.0):
            out.append(f"margin level {ml:.2f} < {self._lim.min_margin_level:.2f}")
        return out

    def flatten_orders(self, account: AccountState) -> list[Order]:
        """Build the orders that close every open position — used by the
        drawdown breaker and the Jun 26 end-of-competition liquidation."""
        orders: list[Order] = []
        for sym, pos in account.positions.items():
            if abs(pos.qty) < 1e-12:
                continue
            side = Side.SELL if pos.qty > 0 else Side.BUY
            orders.append(Order(symbol=sym, side=side, qty=abs(pos.qty),
                                 reason="risk_wall_flatten"))
        return orders


# --- helpers -------------------------------------------------------------
def _finite(x: float) -> bool:
    return x == x and x not in (float("inf"), float("-inf"))


def _projected_net(acct: AccountState, marks, symbol, signed_delta) -> float:
    """Signed net notional across the book after applying the order."""
    total = 0.0
    counted = False
    for s, p in acct.positions.items():
        if s not in marks:
            continue
        notional = p.qty * marks[s]
        if s == symbol:
            notional += signed_delta
            counted = True
        total += notional
    if not counted:
        total += signed_delta
    return total


def _projected_gross(acct: AccountState, marks, symbol, signed_delta) -> float:
    total = 0.0
    for s, p in acct.positions.items():
        if s not in marks:
            continue
        notional = p.qty * marks[s]
        if s == symbol:
            notional += signed_delta
        total += abs(notional)
    if symbol not in acct.positions:
        total += abs(signed_delta)
    return total


def _projected_class_gross(acct, marks, ac, symbol, signed_delta) -> float:
    total = 0.0
    counted_symbol = False
    for s, p in acct.positions.items():
        if s not in marks or asset_class_of(s) != ac:
            continue
        notional = p.qty * marks[s]
        if s == symbol:
            notional += signed_delta
            counted_symbol = True
        total += abs(notional)
    if not counted_symbol and asset_class_of(symbol) == ac:
        total += abs(signed_delta)
    return total
