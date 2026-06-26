# Official Rules — Compliance Map

Every binding rule from the official competition document, mapped to where the
system enforces it. Verified by `scripts/submission_check.py` (gate [A]).

## Account & instruments

| Rule | Value | Where enforced |
|---|---|---|
| Initial funds | 1,000,000 USD | `settings.starting_capital`, `core.INITIAL_CAPITAL` |
| Max leverage | 30x (1:30) | `core.MAX_LEVERAGE`; our **hard cap is 12x** (`risk.hard_max_leverage`) — far inside it |
| Stop-Out level | 30% margin level → forced liquidation = **elimination** | `AccountState.margin_level`; risk wall keeps margin level ≥ 1.0 (margin-safety check) |
| Instrument scope | 15 (8 FX, 2 metals, 5 crypto) | `core.UNIVERSE` — exact official list |

The 15 instruments: AUDUSD, EURCHF, EURGBP, EURUSD, GBPUSD, USDCAD, USDCHF,
USDJPY · XAUUSD, XAGUSD · BARUSD, BTCUSD, ETHUSD, SOLUSD, XRPUSD.

## Final Score (Section 11) — what we optimise

`Final Score = 0.70·ReturnRank + 0.15·DrawdownRank + 0.10·SharpeRank + 0.05·RiskDiscipline`

Implemented exactly in `research/score.py` (rank formula `100·(N−rank)/(N−1)`,
non-annualised 15-minute Sharpe, the <8-observation Sharpe-Rank cap of 50, and
forced-liquidation = elimination). Posture tuned against it in
`scripts/optimize_score.py`. See `docs/SCORE_STRATEGY.md`.

## Risk Discipline (Section 13) — we never even approach a threshold

The rules deduct points for **sustained** breaches (≥10–30 min). We cap
*instantaneously* well inside every threshold so the violation clock never starts,
keeping Risk Discipline at the full 100 (a guaranteed 5% of the score that many
competitors will fumble).

| Rule threshold (sustained) | Our instantaneous cap | Where |
|---|---|---|
| Margin Usage >90% / >95% / >98% | leverage ≤ 12x ⇒ margin usage ≤ 40% | risk wall leverage cap |
| Leverage >28x / >29x / ~30x | hard cap **12x** | `RiskWall.check` (LEVERAGE_CAP) |
| Single-instrument >90% of gross | cap **40%** | `RiskWall.concentration_breaches` (monitor + trim) |
| Net directional >95% of gross | cap **85%** | `RiskWall.concentration_breaches` (monitor + trim) |

Concentration limits are steady-state (the rules are duration-based), so they are
enforced by the diversifying portfolio + a per-cycle monitor in the live runner,
not by blocking individual orders.

## Red-Line Rules (Section 14) — instant DQ, engineered out

| Red line | How we avoid it |
|---|---|
| **Forced liquidation** (→ elimination) | hard 12x leverage cap + 10% drawdown circuit-breaker + margin-level safety ⇒ stop-out is effectively unreachable; this is the #1 design constraint |
| Exploiting vulnerabilities / erroneous quotes / latency loopholes | NaN/garbage-quote rejection (`risk wall BAD_INPUT`); we trade only on validated marks and never special-case anomalous prices |
| API abuse (>500 req/s) | client rate-limited well under the 500/s safe harbor; backoff + idempotency avoid floods (see note below) |
| Multi-account / collusion | single account, single deployment (operational) |

## Execution realism (Section 7)

Partial fills, slippage, and market impact are expected. The system trusts
**exchange state, never local state** (`reconcile`), uses **idempotent** order
submission (no duplicates on retry), and re-reads positions every cycle — so
partial fills and slippage are absorbed by reconciliation rather than assumed
away.

## Sharpe specifics (Sections 12 & 17)

Non-annualised, from 15-minute equity returns; Sharpe = 0 if std = 0; Sharpe Rank
capped at 50 with <8 observations. The Best-Sharpe award needs ≥30 trades, Top 50,
no red-line, and reaching the finals — our trade count is far above 30 and
discipline is clean, so we remain eligible. All encoded in `research/score.py`.

## Rounds (Sections 5 & 15)

Round 1 (22 Jun), Round 2 (23 Jun), Round 3 (24 Jun), Finals (24–26 Jun). Risk
Discipline resets each round; our posture keeps it at 100 every round. The live
runner's calendar handles the 26 Jun close liquidation.

## Note — one item needing a real value at kickoff

The exact API **rate-limit ceiling** and request cadence are venue-specific. Our
client backs off and is idempotent, but the concrete per-second limiter value must
be set from the Syphonix docs at kickoff (marked `TODO(kickoff)`), staying well
under 500/s.
