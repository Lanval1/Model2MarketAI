# Phase 3 — Lock-Down Hardening (Jun 20–21)

> Feature freeze 24h before the deadline. The final day is for breaking your own
> system on purpose, so the market can't break it when you're not watching. Then
> **submit early.**

This phase also folds in the **official-rules reconciliation** (15 instruments,
30x/stop-out margin model, Risk-Discipline caps, rate limiting) and the
**score-aware posture** (see `docs/SCORE_STRATEGY.md` and `docs/RULES_COMPLIANCE.md`).

## Chaos test checklist — all green

`scripts/chaos_test.py` injects each failure and asserts the required behaviour.

| Failure injected | Required behaviour | Result |
|---|---|---|
| Network drops mid-order | reconnect; no duplicate/lost order after reconciliation | ✅ retried 3×; re-send idempotent; position correct |
| Garbage / NaN price data | rejected; no trade fires on bad input | ✅ NaN qty & mark → BAD_INPUT; NaN ticks dropped |
| Exchange API down ~1h | wait, retry, alert; no crash or spiral | ✅ error caught + alerted; backoff exhausts cleanly |
| Claude API call fails | conservative fallback allocation | ✅ fallback verdict (crypto_mult 0.5, confidence 0) |
| Drawdown limit breached | flatten, halt, alert, resume after cooldown | ✅ halt on −12%; flatten generated; auto-resume |
| Jun 26 close approaches | pre-wired liquidation flattens all cleanly | ✅ all positions flat at the close |
| Container killed | restart, recover position + risk state | ✅ venue truth + checkpoint recovered (also `crash_recovery_test.py`) |

```
CHAOS SUITE: 7/7 PASSED ✅ — safe to lock
```

## Submit early — the readiness gate

`scripts/submission_check.py` is the single command that must pass before the
lock (21 Jun, 22:00). It runs:

- **[A] Rules compliance** — 15-instrument scope; leverage cap ≤ 28x; margin
  buffer > 30% stop-out; concentration caps inside 90%/95%; return-seeking vol.
- **[B] Test suite** — 37 tests.
- **[C] Chaos checklist** — 7/7.
- **[D] Crash recovery** — kill & restart.

On success it freezes a **content-hashed lock manifest**
(`data/SUBMISSION_MANIFEST.json`): participant, UTC lock time, a SHA-256 fingerprint
of the codebase, the instrument list, and the risk posture. That hash identifies
exactly what was submitted and is immutable for the five-day live week.

```
READY TO LOCK ✅   codebase hash <fingerprint>
Submit hours early — a calm submission beats a buzzer-beat one.
```

## The discipline that wins the live week

Once locked, the codebase is frozen for five days. There is no patch release. The
system was built so you don't need one: it self-heals (supervisor + Northflank),
recovers state on restart, fails safe on bad data and a dead AI, halts on
drawdown, and **cannot** over-lever into a stop-out. Hands off the wheel; monitor,
log, and build the pitch.

## What still needs a real value at kickoff

- Syphonix live endpoint mappings (`execution/syphonix.py` `TODO(kickoff)`).
- The concrete API rate-limit ceiling (we default to 50/s, an order of magnitude
  under the 500/s safe harbor; confirm and set from the venue docs).
