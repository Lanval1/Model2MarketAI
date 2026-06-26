"""Liveness / status endpoint (stdlib only, no web framework).

Phase 1.5.3 monitoring. Northflank hits `/healthz` for the container health
check; if the trading loop wedges (stops writing its risk checkpoint), the probe
goes 503 and the orchestrator restarts the container — the outer half of
self-healing. `/status` gives a phone-readable JSON snapshot for the leaderboard
couch.

Liveness is inferred from the freshness of `risk_state.json`, which the runner
rewrites every cycle. This deliberately does NOT depend on the loop thread being
responsive to HTTP — a hung loop stops touching the file and is detected.
"""
from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


class _Handler(BaseHTTPRequestHandler):
    state_dir: Path = Path("data")
    stale_after_s: float = 60.0

    def _send(self, code: int, body: dict) -> None:
        payload = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def _risk_age(self) -> float | None:
        f = self.state_dir / "risk_state.json"
        if not f.exists():
            return None
        return time.time() - f.stat().st_mtime

    def do_GET(self):  # noqa: N802 (stdlib naming)
        if self.path.startswith("/healthz"):
            age = self._risk_age()
            alive = age is not None and age <= self.stale_after_s
            self._send(200 if alive else 503,
                       {"status": "ok" if alive else "stale",
                        "checkpoint_age_s": round(age, 1) if age is not None else None})
        elif self.path.startswith("/status"):
            self._send(200, self._status())
        else:
            self._send(404, {"error": "not found"})

    def _status(self) -> dict:
        out: dict = {"ts": time.time()}
        try:
            risk = json.loads((self.state_dir / "risk_state.json").read_text())
            out.update({
                "peak_equity": risk.get("peak_equity"),
                "last_equity": risk.get("last_equity"),
                "halted": risk.get("halted_until", 0) > time.time(),
                "budget_mult": risk.get("budget_mult"),
                "checkpoint_age_s": round(self._risk_age() or -1, 1),
            })
        except Exception:
            out["risk"] = "unavailable"
        return out

    def log_message(self, *_):  # silence default stderr access logging
        return


class HealthServer:
    def __init__(self, state_dir: str | Path = "data", port: int = 8080,
                 stale_after_s: float = 60.0):
        _Handler.state_dir = Path(state_dir)
        _Handler.stale_after_s = stale_after_s
        self._httpd = ThreadingHTTPServer(("0.0.0.0", port), _Handler)
        self.port = self._httpd.server_address[1]
        self._thread: threading.Thread | None = None

    def start(self) -> "HealthServer":
        self._thread = threading.Thread(target=self._httpd.serve_forever,
                                        name="health", daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._httpd.shutdown()
