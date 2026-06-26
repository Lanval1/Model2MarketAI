"""Competition calendar (all times BST = UTC+1 in June).

The live engine is calendar-aware so the Jun 26 close liquidation is pre-wired
and automatic — nobody needs to be at the keyboard. Milestones come straight
from the Winning Implementation Plan's timeline.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

# BST is UTC+1 throughout the competition window (June).
BST = timezone(timedelta(hours=1))


def _bst(y, mo, d, h, mi=0) -> datetime:
    return datetime(y, mo, d, h, mi, tzinfo=BST)


@dataclass(frozen=True)
class Milestones:
    kickoff: datetime = _bst(2026, 6, 15, 18, 0)        # credentials issued
    feature_freeze: datetime = _bst(2026, 6, 20, 22, 0)  # self-imposed, 24h early
    strategy_lock: datetime = _bst(2026, 6, 21, 22, 0)   # no more code changes
    live_open: datetime = _bst(2026, 6, 21, 22, 0)       # live paper trading begins
    cut_top100: datetime = _bst(2026, 6, 24, 22, 0)      # first elimination
    trading_close: datetime = _bst(2026, 6, 26, 22, 0)   # liquidate everything
    finals: datetime = _bst(2026, 6, 27, 9, 0)


class CompetitionCalendar:
    def __init__(self, milestones: Milestones | None = None, clock=None):
        self.m = milestones or Milestones()
        self._clock = clock or (lambda: datetime.now(BST))

    def now(self) -> datetime:
        return self._clock()

    def is_live_window(self) -> bool:
        """True during the live paper-trading window (open ≤ now < close)."""
        return self.m.live_open <= self.now() < self.m.trading_close

    def is_past_close(self) -> bool:
        """True once trading has closed — engine must flatten and stop opening."""
        return self.now() >= self.m.trading_close

    def seconds_to_close(self) -> float:
        return (self.m.trading_close - self.now()).total_seconds()

    def should_liquidate_now(self, buffer_minutes: int = 5) -> bool:
        """Begin liquidation a small buffer *before* the hard close so flatten
        orders complete in time."""
        return self.seconds_to_close() <= buffer_minutes * 60

    def phase(self) -> str:
        now = self.now()
        if now < self.m.kickoff:
            return "pre_kickoff"
        if now < self.m.strategy_lock:
            return "build_week"
        if now < self.m.trading_close:
            return "live_week"
        if now < self.m.finals:
            return "post_close"
        return "finals"
