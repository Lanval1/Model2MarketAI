# Deployment — Northflank (Phase 1.5.3)

Deploy **early** in build week, not the night before lock. The goal is a bot that
runs untouched for the five-day live week, self-heals from crashes, and recovers
position state correctly.

## Two layers of self-healing

```
Northflank container restart policy   ← outer: restarts the whole container
        └── supervisor.py (PID 1)      ← inner: restarts the runner on crash
                └── run_live.py         ← the autonomous trading loop
```

- **Inner (supervisor):** catches a runner crash and restarts it in seconds with
  exponential backoff + a restart-storm guard, without waiting on the orchestrator.
- **Outer (Northflank):** if the whole container dies or the `/healthz` liveness
  probe fails (the trading loop wedged and stopped refreshing its checkpoint),
  Northflank restarts the container.

Because **all critical state is recovered on boot** — positions from exchange
truth, risk peak/halt window from the `/data` volume, idempotency ledger from the
venue — a restart is always safe. Proven by `scripts/crash_recovery_test.py`.

## One-time setup

1. **Create the service** from this repo (Git-backed deployment). Northflank reads
   `/Dockerfile`. Or import `deploy/northflank.json` as the service template.
2. **Attach a persistent volume** mounted at `/data` (see the `volumes` block).
   This is what makes crash recovery real in production — the risk checkpoint and
   decision log survive restarts.
3. **Add secrets** (Project → Secrets), referenced by `runtimeSecrets`:
   - `SYPHONIX_API_KEY`, `SYPHONIX_BASE_URL`
   - `ANTHROPIC_API_KEY`
   - `DOUBLEWORD_API_KEY`
   - `ALERT_WEBHOOK_URL` (Telegram/Discord)
4. **Set runtime env:** `MODE=live`, `LOOP_SECONDS=5`, `HEALTH_PORT=8080`,
   `STATE_DIR=/data`.
5. **Health check:** HTTP liveness on `/healthz` (already in the spec). A 503 means
   the loop's checkpoint is stale → container restart.

## Verify locally before pushing

```bash
# build + run the container locally against the simulator
docker build -t m2m-bot .
docker run --rm -e MODE=mock -e MAX_CYCLES=20 -e LOOP_SECONDS=0 \
  -v "$PWD/data:/data" -p 8080:8080 m2m-bot

# in another shell: liveness + status
curl -s localhost:8080/healthz   # {"status":"ok",...}
curl -s localhost:8080/status    # equity, peak, halted, budgets
```

## Go-live checklist (kickoff → Jun 17 milestone)

- [ ] Container builds and runs on the simulator (`MODE=mock`).
- [ ] Deployed to Northflank with the `/data` volume attached.
- [ ] `/healthz` green; heartbeat + alerts landing on your phone.
- [ ] Forced restart recovers position + risk state (`crash_recovery_test.py`).
- [ ] Flip `MODE=live` once Syphonix credentials are in secrets and the
      `TODO(kickoff)` endpoint mappings in `execution/syphonix.py` are filled.
