"""Phase 1 infrastructure tests: calendar, supervisor, persistence/recovery,
stale-data guard, and the health endpoint."""
import json
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

from config.settings import RiskLimits, Settings
from model_to_market.core import Order, Side
from model_to_market.execution.mock import MockExchangeClient
from model_to_market.live.calendar import BST, CompetitionCalendar, Milestones
from model_to_market.live.health import HealthServer
from model_to_market.live.supervisor import Supervisor, SupervisorConfig
from model_to_market.risk.risk_wall import RiskWall


# ---------------- calendar ----------------
def _cal_at(dt):
    return CompetitionCalendar(Milestones(), clock=lambda: dt)


def test_calendar_phases():
    assert _cal_at(datetime(2026, 6, 14, 12, tzinfo=BST)).phase() == "pre_kickoff"
    assert _cal_at(datetime(2026, 6, 16, 12, tzinfo=BST)).phase() == "build_week"
    assert _cal_at(datetime(2026, 6, 23, 12, tzinfo=BST)).phase() == "live_week"
    assert _cal_at(datetime(2026, 6, 27, 12, tzinfo=BST)).phase() == "finals"


def test_calendar_close_and_liquidation_window():
    cal = _cal_at(datetime(2026, 6, 26, 21, 58, tzinfo=BST))  # 2 min before close
    assert cal.should_liquidate_now() and not cal.is_past_close()
    after = _cal_at(datetime(2026, 6, 26, 22, 1, tzinfo=BST))
    assert after.is_past_close()


# ---------------- supervisor ----------------
def test_supervisor_restarts_then_clean_exit():
    calls = {"n": 0}

    def fake_run(cmd):
        calls["n"] += 1
        class R: returncode = 1 if calls["n"] < 3 else 0
        return R()

    sup = Supervisor(SupervisorConfig(cmd=["x"], base_backoff_s=0, max_backoff_s=0),
                     runner=fake_run)
    rc = sup.serve()
    assert rc == 0 and calls["n"] == 3  # crashed twice, restarted, then clean


def test_supervisor_storm_guard():
    def always_crash(cmd):
        class R: returncode = 1
        return R()

    sup = Supervisor(SupervisorConfig(cmd=["x"], max_restarts=3,
                                      base_backoff_s=0, max_backoff_s=0),
                     runner=always_crash)
    assert sup.serve() == 1  # gives up after a restart storm


# ---------------- persistence / recovery ----------------
def test_risk_state_roundtrip(tmp_path):
    p = tmp_path / "risk.json"
    w = RiskWall(RiskLimits(), state_path=p)
    w.update_equity(1_000_000)
    w.update_equity(1_050_000)          # peak rises
    w.save_state()
    w2 = RiskWall(RiskLimits(), state_path=p)   # fresh instance loads from disk
    assert abs(w2.state.peak_equity - 1_050_000) < 1e-6


def test_mock_venue_persists_positions_and_idempotency(tmp_path):
    p = tmp_path / "venue.json"
    c = MockExchangeClient(state_path=p)
    c.authenticate()
    o = Order("BTCUSD", Side.BUY, 0.5)
    c.place_order(o)
    # new client off the same file = "restarted venue"
    c2 = MockExchangeClient(state_path=p)
    c2.authenticate()
    assert c2.get_account_state().positions["BTCUSD"].qty == 0.5
    cash_before = c2.get_account_state().cash
    c2.place_order(o)                    # same client_order_id after restart
    assert abs(c2.get_account_state().cash - cash_before) < 1e-9  # no duplicate


# ---------------- health endpoint ----------------
def test_health_liveness_fresh_and_stale(tmp_path):
    (tmp_path / "risk_state.json").write_text(json.dumps(
        {"peak_equity": 1e6, "last_equity": 1e6, "halted_until": 0}))
    srv = HealthServer(state_dir=tmp_path, port=0, stale_after_s=60).start()
    try:
        with urllib.request.urlopen(f"http://localhost:{srv.port}/healthz") as r:
            assert r.status == 200
        with urllib.request.urlopen(f"http://localhost:{srv.port}/status") as r:
            body = json.loads(r.read())
            assert body["peak_equity"] == 1e6
        # make the checkpoint look stale -> liveness must fail (503)
        old = time.time() - 9999
        import os
        os.utime(tmp_path / "risk_state.json", (old, old))
        try:
            urllib.request.urlopen(f"http://localhost:{srv.port}/healthz")
            assert False, "expected 503"
        except urllib.error.HTTPError as e:
            assert e.code == 503
    finally:
        srv.stop()


def test_rate_limiter_caps_throughput():
    """Token bucket must throttle to ~the configured rate (API-abuse safe harbor)."""
    import time as _t
    from model_to_market.execution.syphonix import _RateLimiter
    rl = _RateLimiter(rate_per_sec=50.0, burst=1.0)
    start = _t.monotonic()
    for _ in range(6):
        rl.acquire()
    elapsed = _t.monotonic() - start
    # without throttling 6 calls take ~microseconds; the limiter forces real delay
    assert elapsed >= 0.04
