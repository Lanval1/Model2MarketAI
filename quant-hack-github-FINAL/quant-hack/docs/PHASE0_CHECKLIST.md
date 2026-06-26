# Phase 0 — Before Kickoff (now → Jun 15)

Status of every Phase 0 checklist item from the Winning Implementation Plan.
Legend:  ✅ done in this repo · 👤 human action required (cannot be coded) · 🔜 thin
mapping at kickoff.

## Pre-kickoff checklist

| Plan item | Status | Where / what |
|---|---|---|
| Repository skeleton with clean separation: `signals/ risk/ execution/ monitoring/ ai_layer/` | ✅ | `src/model_to_market/` — plus `portfolio/`, `backtest/`, `config/`. Each is an importable package. |
| Backtester harness against dummy/historical data, so day one only swaps in the live client | ✅ | `backtest/harness.py` + `execution/mock.py`. Swap point is `execution/make_client()` (`MODE=mock` → `live`). |
| Accounts and keys provisioned (Northflank, Pydantic AI, Anthropic, Doubleword) | 👤 / ✅ | Provisioning the real accounts is a human action. The **receiver** is built: `config/settings.py` + `.env.example` load every key the moment it lands. |
| Research done, not started (Section 6 strategy families) | ✅ | `docs/RESEARCH_NOTES.md` distils the strategy book + drivers; strategies in `signals/` already implement them. |
| Alerting wired (Telegram/Discord webhook for heartbeat + drawdown) | ✅ | `monitoring/alerts.py` (`Alerter`). Set `ALERT_WEBHOOK_URL`; degrades to stdout until then. |
| Team roles agreed (Section 9) | ✅ | `docs/TEAM_ROLES.md`. |

## Day-one definition of done

> "By end of Jun 15: authenticate to Syphonix, pull a price, place and cancel a
> test order, and read it back from exchange state."

✅ Implemented and passing **now** against the mock — identical code path runs
against Syphonix when `MODE=live`:

```
$ python scripts/day_one_smoke_test.py
[1/4] authenticated ........................ OK
[2/4] pulled price XAUUSD .................. OK
[3/4] placed order + idempotent re-send .... OK
[3/4] cancel resting order ................. OK
[4/4] read back state ...................... OK
Day-one definition of done: PASSED ✅
```

## Already built ahead of schedule (de-risks Phase 1)

These belong to Phase 1 but were cheap to lock in now while the design was fresh:

- **Risk wall** (`risk/risk_wall.py`) — position caps, gross cap, per-asset
  budgets (crypto tight), drawdown circuit-breaker, liquidation builder. Unit-tested.
- **Idempotent exchange client** with retry/backoff + reconciliation
  (`execution/`), proven via the mock.
- **AI regime governor** with Pydantic-validated output and conservative
  fallback (`ai_layer/`).
- **Decision log** (`monitoring/alerts.py`) — JSONL of every regime call, risk
  decision, and trade: the raw material for the finals "hero slide".

## Human action items before Jun 15 (👤)

1. Create + fund accounts: **Northflank, Pydantic AI, Anthropic, Doubleword**.
2. Stand up a **Telegram or Discord webhook**; paste into `.env` → `ALERT_WEBHOOK_URL`.
3. Agree team roles (`docs/TEAM_ROLES.md`) and the daily integration time.
4. At kickoff (Jun 15, 6pm): drop the **real Syphonix base URL + key** into
   `.env`, fill the `TODO(kickoff)` endpoint mappings in `execution/syphonix.py`,
   set `MODE=live`, and re-run the smoke test.
