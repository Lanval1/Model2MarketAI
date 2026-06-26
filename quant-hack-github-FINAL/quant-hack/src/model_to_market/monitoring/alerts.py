"""Monitoring, alerting, and the decision log.

Phase 0 wires alerting; Phase 4 says "log everything richly ... this log is your
finals presentation material." Two pieces:

  * Alerter  — fire-and-forget Telegram/Discord webhook for heartbeats, drawdown
               trips, crashes, and stale-data warnings. Degrades to stdout if no
               webhook is configured, so nothing crashes in Phase 0.
  * DecisionLog — append-only JSONL of every regime verdict, risk decision, and
               trade. This is the evidence trail for the "hero slide": the moment
               the AI layer cut risk before a volatility spike.
"""
from __future__ import annotations

import json
import time
from pathlib import Path

try:
    import requests
except Exception:  # pragma: no cover
    requests = None  # type: ignore


class Alerter:
    def __init__(self, webhook_url: str = "", heartbeat_seconds: int = 300):
        self.webhook_url = webhook_url
        self.heartbeat_seconds = heartbeat_seconds
        self._last_heartbeat = 0.0

    def _post(self, text: str) -> None:
        if self.webhook_url and requests is not None:
            try:
                # Works for Discord ({"content": ...}); Telegram bot webhooks use
                # {"text": ...}. Send both keys so either accepts it.
                requests.post(self.webhook_url,
                              json={"content": text, "text": text}, timeout=5)
                return
            except Exception:
                pass  # never let alerting crash the trader
        print(f"[ALERT] {text}", flush=True)

    def alert(self, level: str, msg: str) -> None:
        self._post(f"{level.upper()} · {msg}")

    def heartbeat(self, equity: float, gross: float, regime: str) -> None:
        now = time.time()
        if now - self._last_heartbeat < self.heartbeat_seconds:
            return
        self._last_heartbeat = now
        self._post(f"heartbeat · equity=${equity:,.0f} gross=${gross:,.0f} regime={regime}")

    # explicit critical events
    def drawdown_trip(self, dd: float) -> None:
        self.alert("critical", f"drawdown circuit-breaker tripped at {dd:.2%} — flattening")

    def crash(self, err: str) -> None:
        self.alert("critical", f"process crash: {err}")

    def stale_data(self, symbol: str, age: float) -> None:
        self.alert("warning", f"stale data {symbol} ({age:.0f}s) — trading paused")


class DecisionLog:
    """Append-only JSONL. One line per event; trivially replayable into the deck."""

    def __init__(self, path: str | Path = "data/decision_log.jsonl"):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _write(self, kind: str, payload: dict) -> None:
        rec = {"ts": time.time(), "kind": kind, **payload}
        with self.path.open("a") as f:
            f.write(json.dumps(rec, default=str) + "\n")

    def regime(self, verdict, features: str) -> None:
        self._write("regime", {
            "regime": verdict.regime.value,
            "confidence": verdict.confidence,
            "multipliers": verdict.multipliers(),
            "rationale": verdict.rationale,
            "features": features,
        })

    def risk_decision(self, symbol: str, approved: bool, reason: str, detail: str) -> None:
        self._write("risk", {"symbol": symbol, "approved": approved,
                              "reason": reason, "detail": detail})

    def trade(self, fill) -> None:
        self._write("trade", {"symbol": fill.symbol, "side": fill.side.value,
                              "qty": fill.qty, "price": fill.price,
                              "status": fill.status.value})
