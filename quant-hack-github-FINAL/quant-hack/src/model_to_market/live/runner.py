"""The live runner — autonomous, self-healing trading loop.

Wraps the TradingEngine with everything the five-day hands-off week needs
(Phase 1.5.1 + 5.3):

  * recover()       — on startup, read exchange truth + reload risk state; the
                      bot holds no critical local state ("trust exchange state").
  * stale-data guard— pause trading if quotes go stale; alert; resume when fresh.
  * reconcile loop  — periodically re-read truth and re-assert risk invariants.
  * heartbeat       — periodic "alive" ping to your phone.
  * calendar close  — pre-wired Jun 26 liquidation; flatten and stop, untouched.
  * graceful stop   — SIGTERM/SIGINT flatten-or-hold then exit cleanly.
  * crash handling  — any unexpected error is logged + alerted + state saved,
                      then re-raised so the supervisor restarts the process.

The loop is deterministic and injectable (clock, max_cycles) so it is fully
testable without real time or a real venue.
"""
from __future__ import annotations

import signal
import time
from dataclasses import dataclass, field

from model_to_market.backtest.harness import EngineResult, TradingEngine
from model_to_market.core import AccountState, Side, asset_class_of
from model_to_market.live.calendar import CompetitionCalendar
from model_to_market.monitoring.alerts import Alerter
from model_to_market.monitoring.logging_setup import get_logger, kv


@dataclass
class RunnerConfig:
    loop_seconds: float = 5.0
    reconcile_every: int = 12      # cycles between full reconciliations
    stale_seconds: float = 30.0    # pause if freshest quote older than this
    flatten_on_shutdown: bool = False  # competition usually wants positions held
    max_cycles: int | None = None  # None = run forever; set in tests


class LiveRunner:
    def __init__(self, engine: TradingEngine, calendar: CompetitionCalendar,
                 settings, config: RunnerConfig | None = None,
                 alerter: Alerter | None = None, logger=None, clock=time.time,
                 tick_hook=None):
        self.engine = engine
        self.cal = calendar
        self.settings = settings
        self.cfg = config or RunnerConfig()
        self.alerter = alerter or engine.alerter
        self.log = logger or get_logger()
        self._clock = clock
        # advances the simulated venue each cycle when running live-on-sim; in
        # true live mode the real market moves itself and this is None.
        self._tick_hook = tick_hook
        self._stop = False
        self._paused = False
        self._cycle = 0
        self._liquidated = False

    # --- lifecycle -------------------------------------------------------
    def install_signal_handlers(self) -> None:
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                signal.signal(sig, self._on_signal)
            except (ValueError, OSError):
                pass  # not in main thread (e.g. tests) — fine

    def _on_signal(self, *_):
        self.log.info("shutdown signal received", extra=kv(event="shutdown_signal"))
        self._stop = True

    def recover(self) -> AccountState:
        """Read truth back from the exchange and reload persisted risk state.
        This is the entire crash-recovery story: we trust the venue, not local
        memory, so there is nothing fragile to rebuild."""
        if not self.engine.client.authenticate():
            raise RuntimeError("recover: authentication failed")
        state = self.engine.client.get_account_state()
        marks = self.engine.client.get_marks(self.engine.symbols)
        equity = state.equity(marks)
        # risk wall already loaded its persisted state in __init__ (peak equity,
        # halt window). Seed peak with current equity if starting fresh.
        if self.engine.risk.state.peak_equity <= 0:
            self.engine.risk.state.peak_equity = equity
        self.engine.risk.save_state()
        n_pos = len([p for p in state.positions.values() if abs(p.qty) > 1e-12])
        self.log.info("recovered from exchange truth",
                      extra=kv(event="recover", equity=round(equity, 2),
                               open_positions=n_pos,
                               halted=self.engine.risk.is_halted()))
        self.alerter.alert("info", f"recovered: equity=${equity:,.0f} "
                                   f"positions={n_pos} phase={self.cal.phase()}")
        return state

    # --- the loop --------------------------------------------------------
    def run(self) -> EngineResult:
        self.install_signal_handlers()
        result = EngineResult()
        try:
            self.recover()
            while not self._stop:
                self._cycle += 1
                self._tick(result)
                if self.cfg.max_cycles and self._cycle >= self.cfg.max_cycles:
                    break
                if self._stop:
                    break
                time.sleep(self.cfg.loop_seconds)
        except Exception as exc:  # noqa: BLE001 — top-level safety net
            self.log.error("fatal loop error", exc_info=True,
                           extra=kv(event="crash", error=str(exc)))
            self.alerter.crash(f"{type(exc).__name__}: {exc}")
            self.engine.risk.save_state()
            raise          # exit non-zero so the supervisor restarts us
        finally:
            self._shutdown(result)
        return result

    def _tick(self, result: EngineResult) -> None:
        # 0. advance the simulated venue when running live-on-sim (no-op live)
        if self._tick_hook is not None:
            self._tick_hook()

        # 1. calendar: liquidate at the Jun 26 close, then stop opening risk
        if self.cal.should_liquidate_now() and not self._liquidated:
            self._liquidate("competition_close")
            self._liquidated = True
        if self.cal.is_past_close():
            self._stop = True
            return

        # 2. stale-data guard
        marks, max_age = self._fresh_marks()
        if max_age > self.cfg.stale_seconds:
            if not self._paused:
                self._paused = True
                self.alerter.stale_data("feed", max_age)
                self.log.info("trading paused: stale data",
                              extra=kv(event="pause_stale", age=round(max_age, 1)))
            return
        if self._paused:
            self._paused = False
            self.log.info("data fresh again, resuming",
                          extra=kv(event="resume"))

        # 3. trade one step (engine does AI → portfolio → risk wall → execute)
        self.engine.step_once(result)

        # 4. periodic reconciliation against exchange truth
        if self._cycle % self.cfg.reconcile_every == 0:
            self._reconcile()

        # 5. persist risk state + heartbeat
        self.engine.risk.save_state()
        account = self.engine.client.get_account_state()
        eq = account.equity(marks)
        gross = account.gross_exposure(marks)
        self.alerter.heartbeat(eq, gross, self.cal.phase())
        self.log.info("cycle", extra=kv(event="cycle", n=self._cycle,
                                        equity=round(eq, 2), gross=round(gross, 2),
                                        halted=self.engine.risk.is_halted()))

    # --- reconciliation: trust the venue, re-assert invariants ----------
    def _reconcile(self) -> None:
        try:
            truth = self.engine.client.get_account_state()
        except Exception as exc:  # venue unreachable
            self.alerter.alert("warning", f"reconcile: venue unreachable ({exc})")
            return
        marks = self.engine.client.get_marks(self.engine.symbols)
        equity = truth.equity(marks) or self.engine.risk.state.last_equity
        breaches = []
        for sym, pos in truth.positions.items():
            if sym not in marks:
                continue
            notional = abs(pos.qty * marks[sym])
            cap = self.engine.risk._lim.max_position_pct_equity * equity
            if notional > cap * 1.05:  # 5% tolerance before forced correction
                breaches.append((sym, notional, cap))
        if breaches:
            for sym, notional, cap in breaches:
                self.alerter.alert("warning",
                                   f"reconcile breach {sym}: {notional:.0f} > cap {cap:.0f} — trimming")
                pos = truth.positions[sym]
                side = Side.SELL if pos.qty > 0 else Side.BUY
                # trim back toward the cap
                trim_qty = abs(pos.qty) * (1 - cap / notional)
                from model_to_market.core import Order
                self.engine.client.place_order(
                    Order(sym, side, trim_qty, reason="reconcile_trim"))

        # competition Risk-Discipline monitor: single-instrument / net-directional /
        # leverage / margin-level. Alert early so no 30-minute violation clock starts.
        conc = self.engine.risk.concentration_breaches(truth, marks)
        if conc:
            self.alerter.alert("warning", "risk-discipline watch: " + "; ".join(conc))
            self.log.info("concentration_watch", extra=kv(event="concentration",
                                                          breaches=conc))
        self.log.info("reconciled", extra=kv(event="reconcile",
                                             equity=round(equity, 2),
                                             breaches=len(breaches)))

    # --- helpers ---------------------------------------------------------
    def _fresh_marks(self) -> tuple[dict[str, float], float]:
        """Return marks and the age (s) of the freshest quote. If even the
        freshest quote is old, the feed is stale and trading pauses."""
        marks: dict[str, float] = {}
        now = self._clock()
        ages = []
        for sym in self.engine.symbols:
            try:
                q = self.engine.client.get_quote(sym)
            except Exception:
                continue
            if q.bid > 0 and q.ask > 0:
                marks[sym] = q.mid
                ages.append(now - q.ts)
        if not ages:
            return marks, float("inf")
        return marks, min(ages)

    def _liquidate(self, reason: str) -> None:
        account = self.engine.client.get_account_state()
        orders = self.engine.risk.flatten_orders(account)
        for o in orders:
            o.reason = reason
            self.engine.client.place_order(o)
        self.alerter.alert("critical", f"liquidated all positions ({reason})")
        self.log.info("liquidated", extra=kv(event="liquidate", reason=reason,
                                             orders=len(orders)))

    def _shutdown(self, result: EngineResult) -> None:
        if self.cfg.flatten_on_shutdown and not self._liquidated:
            try:
                self._liquidate("shutdown")
            except Exception:
                self.log.error("shutdown liquidation failed", exc_info=True)
        self.engine.risk.save_state()
        self.log.info("stopped", extra=kv(event="stop", cycles=self._cycle))
