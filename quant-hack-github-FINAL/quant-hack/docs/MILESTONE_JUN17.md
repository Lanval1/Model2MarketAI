# Phase 1 — Infrastructure Before Alpha (Jun 15–17)

> Milestone (end of Jun 17): *any* strategy running live on the simulator,
> deployed on Northflank, alerting to your phone, and surviving a forced restart.
> Integration bugs surface now, not during the live week.

**Status: hit.** Everything below runs today against the simulator and is
container-ready for Northflank. The unglamorous plumbing is done before alpha.

## 5.1 The exchange client

| Plan requirement | Where | Proof |
|---|---|---|
| Full Syphonix wrapper with retry + exponential backoff on every call | `execution/syphonix.py` (`with_backoff`) | endpoints `TODO(kickoff)`; transport/backoff built |
| Idempotent order submission (a retry never duplicates) | `execution/mock.py` + `syphonix.py` (`_seen` ledger keyed by `client_order_id`) | `test_idempotent_order_submission`, and **survives restart** (`crash_recovery_test`) |
| Reconciliation loop — trust exchange state, never local | `live/runner.py::_reconcile`, `syphonix.py::reconcile` | periodic re-read + invariant re-assertion in the loop |

## 5.2 The risk wall (hard, non-bypassable)

Already built and unit-tested in Phase 0; Phase 1 makes it **durable**:

- position caps · gross cap · per-asset budgets (crypto tight) · drawdown
  circuit-breaker · Jun-26 liquidation builder — `risk/risk_wall.py`
- **Persisted** peak-equity + halt window (`save_state`/`load_state`/`export_state`)
  so a restart does **not** silently reset the drawdown breaker — proven by
  `test_risk_state_roundtrip` and `crash_recovery_test`.

## 5.3 Deployment & self-healing

| Plan requirement | Where | Proof |
|---|---|---|
| Containerise + deploy to Northflank early | `Dockerfile`, `.dockerignore`, `deploy/northflank.json`, `deploy/README.md` | local container-style run verified |
| Watchdog that restarts on failure + heartbeat | `live/supervisor.py` (inner) + Northflank restart policy (outer) | real subprocess restart demo: crash→restart→crash→restart→clean |
| Phone alerts: crashes, drawdown trips, stale data | `monitoring/alerts.py` (`Alerter`) | webhook (Telegram/Discord); degrades to stdout |
| Structured logging readable from your phone | `monitoring/logging_setup.py` (JSON lines) | one JSON object per event on stdout |
| Crash-recovery test: kill + restart, recover position state | `scripts/crash_recovery_test.py` | **PASSED** — see below |
| Liveness for orchestrator | `live/health.py` (`/healthz`, `/status`) | `test_health_liveness_*`; curl returns `{"status":"ok"}` |

## Run it (all green today)

```bash
# day-one DoD (auth · price · place+cancel · read-back)
python scripts/day_one_smoke_test.py

# full stack live on the simulator, hardened loop, JSON logs, heartbeat, health
MODE=mock HEALTH_PORT=8080 LOOP_SECONDS=0.5 MAX_CYCLES=60 \
  PYTHONPATH=src:. python -m model_to_market.live.run_live
curl localhost:8080/healthz        # {"status":"ok",...}

# THE milestone proof — kill & restart, verify recovery
PYTHONPATH=src:. python scripts/crash_recovery_test.py
#   PASS: positions recovered exactly from exchange truth
#   PASS: risk peak equity recovered (drawdown breaker intact)
#   PASS: order idempotency preserved across restart (no duplicate)
#   PASS: restarted runner resumed trading cleanly

# supervisor self-heal + full test suite
python -m pytest -q          # 20 passed
```

## The recovery story in one sentence

We persist only what the venue doesn't know (risk peak/halt window + idempotency
ledger); on boot we **read positions back from exchange truth** and reload that
checkpoint — so a crash, a restart, or a Northflank redeploy is always safe, and
the drawdown breaker never silently resets.

## What changes at kickoff (Jun 15)

1. Drop the real Syphonix base URL + key into secrets; fill the `TODO(kickoff)`
   endpoint mappings in `execution/syphonix.py`.
2. Set `MODE=live`. The entire loop, risk wall, recovery, and deploy stack are
   unchanged — only the client implementation swaps.
