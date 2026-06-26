"""Watchdog / supervisor.

Phase 1.5.3: "Watchdog that restarts the process on failure and emits a
heartbeat." Runs the live runner as a child process and restarts it on any
non-clean exit, with exponential backoff and a restart-storm guard. Northflank's
container restart policy is the outer safety net; this is the inner one, so a
single crash self-heals in seconds without waiting on the orchestrator.

Because the runner recovers all state from the exchange on startup, a restart is
safe: no duplicate orders (idempotency ledger persists), no reset drawdown
breaker (risk state persists), positions read back from venue truth.
"""
from __future__ import annotations

import subprocess
import sys
import time
from dataclasses import dataclass

from model_to_market.monitoring.alerts import Alerter
from model_to_market.monitoring.logging_setup import get_logger, kv


@dataclass
class SupervisorConfig:
    cmd: list[str]
    max_restarts: int = 50          # storm guard over the window below
    storm_window_s: float = 600.0   # if too many restarts in this window, give up
    base_backoff_s: float = 2.0
    max_backoff_s: float = 60.0
    heartbeat_s: float = 300.0


class Supervisor:
    def __init__(self, config: SupervisorConfig, alerter: Alerter | None = None,
                 logger=None, runner=subprocess.run):
        self.cfg = config
        self.alerter = alerter or Alerter()
        self.log = logger or get_logger("supervisor")
        self._run = runner          # injectable for tests
        self._restart_times: list[float] = []

    def _storming(self, now: float) -> bool:
        self._restart_times = [t for t in self._restart_times
                               if now - t < self.cfg.storm_window_s]
        return len(self._restart_times) >= self.cfg.max_restarts

    def serve(self) -> int:
        attempt = 0
        while True:
            now = time.time()
            if self._storming(now):
                self.alerter.alert("critical",
                                   "supervisor: restart storm — giving up, human needed")
                self.log.error("restart storm; exiting", extra=kv(event="storm"))
                return 1

            self.log.info("starting child", extra=kv(event="child_start",
                                                     cmd=" ".join(self.cfg.cmd)))
            rc = self._run(self.cfg.cmd)
            code = getattr(rc, "returncode", rc)

            if code == 0:
                self.log.info("child exited cleanly; supervisor done",
                              extra=kv(event="child_clean_exit"))
                return 0

            # non-zero -> crash; record, alert, back off, restart
            self._restart_times.append(time.time())
            attempt += 1
            backoff = min(self.cfg.max_backoff_s,
                          self.cfg.base_backoff_s * (2 ** min(attempt - 1, 5)))
            self.alerter.alert("warning",
                               f"child crashed (rc={code}); restart #{attempt} in {backoff:.0f}s")
            self.log.info("child crashed; backing off",
                          extra=kv(event="child_crash", rc=code, attempt=attempt,
                                   backoff=backoff))
            time.sleep(backoff)


def main() -> int:
    """Entry point used by the container: supervise the live runner module."""
    cmd = [sys.executable, "-m", "model_to_market.live.run_live"]
    sup = Supervisor(SupervisorConfig(cmd=cmd))
    return sup.serve()


if __name__ == "__main__":
    raise SystemExit(main())
