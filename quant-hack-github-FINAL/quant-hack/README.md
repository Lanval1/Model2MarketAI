# Model to Market — The Quantitative Hack

**Participant:** Lanval Jerome O'Garro Jr · **Markets:** FX · Gold · Silver · Crypto (15 instruments)

A risk-walled, multi-strategy trading system with a Claude-based risk governor,
aimed at the official **Final Score** (70% Return · 15% Drawdown · 10% Sharpe ·
5% Risk Discipline) under one inviolable constraint: **forced liquidation =
elimination, so survival comes first.**

> **Competition submission:** see **[`SUBMISSION.md`](SUBMISSION.md)** for the
> partner-tech overview, data usage, and demo. **Status:** 37 tests passing ·
> chaos suite 7/7 · rules-aligned (15 instruments, 30x/stop-out, score-tuned).

Syphonix is controlled **AI-natively** (chat agents, no order API key for this
event). The same engine that backs the simulator computes the signals, sizing,
and risk checks that drive the four chats — see **[`syphonix/`](syphonix/)**.

The core thesis: take calibrated, diversified, return-seeking risk, bounded so
hard that elimination is impossible and Risk Discipline stays at 100 — and let
over-leveraged competitors thin the field. *Survive first; score second.*

---

## Architecture

Data flows one way, and the **deterministic risk wall always has the final say**.
Claude governs *risk budgets*, never orders.

```
            ┌─────────────────────────────────────────────┐
 market ───▶│  PriceHistory  (bounded rolling buffer)      │
 data       └─────────────────────────────────────────────┘
                 │                         │
                 ▼                         ▼
   ┌───────────────────────┐   ┌───────────────────────────────┐
   │  AI layer (Claude)    │   │  Strategy book (signals)       │
   │  regime → budgets     │   │  • gold/silver ratio (core)    │
   │  Pydantic-validated   │   │  • FX momentum    (core)       │
   │  fail-safe fallback   │   │  • crypto rel-val (satellite)  │
   └──────────┬────────────┘   └───────────────┬───────────────┘
              │ budget multipliers              │ raw signals
              ▼                                 ▼
            ┌─────────────────────────────────────────────┐
            │  Portfolio construction                     │
            │  inverse-vol weight + portfolio vol target  │
            └───────────────────────┬─────────────────────┘
                                    │ target notionals → order diffs
                                    ▼
            ┌─────────────────────────────────────────────┐
            │  ★ RISK WALL ★  (hard, non-bypassable)       │
            │  position caps · gross cap · asset budgets · │
            │  drawdown circuit-breaker · liquidation      │
            └───────────────────────┬─────────────────────┘
                                    │ approved orders only
                                    ▼
            ┌─────────────────────────────────────────────┐
            │  ExchangeClient  (mock  ⇄  Syphonix)         │
            │  retry/backoff · idempotent · reconcile      │
            └─────────────────────────────────────────────┘
```

## Repo layout

```
src/model_to_market/
  core.py              shared domain types (orders, fills, positions, universe)
  execution/           ExchangeClient interface + mock simulator + Syphonix client
  risk/                the risk wall — the survival layer
  signals/             the strategy book + rolling price history
  portfolio/           inverse-vol weighting + portfolio vol targeting
  ai_layer/            Pydantic schemas + Claude regime governor (with fallback)
  monitoring/          webhook alerts, heartbeat, JSONL decision log, JSON logging
  backtest/            shared trading engine + simulator harness
  live/                autonomous runner · supervisor (watchdog) · calendar · health · entrypoint
  research/            scenario generator · replay venue · metrics · evaluation · official score model
config/                typed settings + risk limits (reads .env) — rule-aligned, score-tuned
deploy/                northflank.json · deployment guide  (+ Dockerfile at root)
scripts/               day_one_smoke_test · run_backtest · crash_recovery_test · research · optimize_score · chaos_test · submission_check
tests/                 risk wall + execution + AI + live-infra + research + score tests
docs/                  PHASE0_CHECKLIST · MILESTONE_JUN17 · PHASE2_RESEARCH · PHASE3_LOCKDOWN · RULES_COMPLIANCE · SCORE_STRATEGY · TEAM_ROLES · RESEARCH_NOTES
```

## Quickstart

```bash
pip install -r requirements.txt          # or: pip install -e .
cp .env.example .env                      # fill keys as credits land (optional in mock)

python scripts/day_one_smoke_test.py      # auth · price · place+cancel · read-back
python scripts/run_backtest.py 3000       # full stack on the simulator → Sharpe
python -m pytest -q                        # risk-wall + execution + schema tests
```

The smoke test is the **day-one definition of done**, runnable now against the
mock and unchanged against Syphonix at kickoff. The backtest validates the
*plumbing and risk control* end to end (Sharpe magnitude on the random feed is
not meaningful — real data arrives in the live week).

## Phase 1 — run it live (on the simulator) + crash recovery

```bash
# autonomous hardened loop: JSON logs, heartbeat, stale-data guard, liveness
MODE=mock HEALTH_PORT=8080 LOOP_SECONDS=0.5 MAX_CYCLES=60 \
  PYTHONPATH=src:. python -m model_to_market.live.run_live
curl localhost:8080/healthz                  # {"status":"ok",...}

# THE Jun-17 milestone: kill & restart, verify state recovery
PYTHONPATH=src:. python scripts/crash_recovery_test.py

# self-healing supervisor is the container entrypoint
PYTHONPATH=src:. python -m model_to_market.live.supervisor
```

Deployment to Northflank (container + persistent volume + health check) is in
`deploy/` — see `deploy/README.md` and `docs/MILESTONE_JUN17.md`.

## Phase 2 — strategy research

```bash
# rank candidates on simulated Sharpe + turnover, across structured scenarios:
# specialisation, return-correlation, AI-overlay A/B, and a robustness scan
PYTHONPATH=src:. python scripts/research.py 6 900     # seeds steps  (~2-3 min)
PYTHONPATH=src:. python scripts/research.py 3 500     # quick (~30s)
```

Findings and the locked book are in `docs/PHASE2_RESEARCH.md`. Headline: three
near-uncorrelated strategies, each harvesting its own market structure (and ~0 on
pure noise); robust parameters on a plateau; the AI overlay kept as a clamped,
fail-safe governor.

## Phase 3 — rules alignment, score optimisation, lock-down

Aligned to the **official rules** (15 instruments, 30x max leverage / 30% stop-out,
Risk-Discipline caps) and aimed at the **real Final Score** (70% Return · 15%
Drawdown · 10% Sharpe · 5% Risk Discipline) — not the Sharpe-only race the plan
assumed. See `docs/RULES_COMPLIANCE.md` and `docs/SCORE_STRATEGY.md`.

```bash
# tune risk posture against the official Final Score (vs a simulated field)
PYTHONPATH=src:. python scripts/optimize_score.py 4 600

# break it on purpose — the chaos checklist that must be green before lock
PYTHONPATH=src:. python scripts/chaos_test.py            # 7/7

# the single pre-lock gate: rules + tests + chaos + crash-recovery, then freeze
PYTHONPATH=src:. python scripts/submission_check.py      # writes SUBMISSION_MANIFEST.json
```

Posture (score-tuned, survival-bounded): vol target 0.35, hard leverage cap 12x,
10% drawdown breaker — calibrated return-seeking risk that can never reach the 30%
stop-out (forced liquidation = elimination). Survive first; score second.

## The golden rule

> Claude never fires an order. It governs risk budgets and regime state. The
> deterministic risk wall sits between every signal and the exchange and cannot
> be bypassed — even if the model returns nonsense, the system stays safe.

## What's stubbed until kickoff

Only the live venue specifics: `execution/syphonix.py` has the retry/backoff,
idempotency, and reconciliation built and tested via the mock — the endpoint
paths and field names are marked `TODO(kickoff)` and are a thin mapping job once
the API docs land. Real account/credit provisioning is a human action (see
`docs/PHASE0_CHECKLIST.md`).
```
```
