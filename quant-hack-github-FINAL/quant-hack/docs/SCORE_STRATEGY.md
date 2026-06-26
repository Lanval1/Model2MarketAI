# Winning the Final Score — Strategy

For: **Lanval Jerome O'Garro Jr** (participant *i*).
Objective: maximise `Final Score = 0.70·ReturnRank + 0.15·DrawdownRank +
0.10·SharpeRank + 0.05·RiskDiscipline`.

## The insight that changes everything

The implementation plan was built for a **Sharpe-ranked** race — "a low-volatility,
market-neutral grind." The official rules are different: **70% of the score is
Return**, only 10% is Sharpe. A near-zero-vol book that wins on Sharpe will lose
on the 70% that actually decides standings.

So the posture has been re-aimed: **take real, return-seeking risk** — but bounded
hard, because three forces pull the other way:

1. **Drawdown rank (15%)** rewards a smooth equity curve.
2. **Forced liquidation = elimination** (red line). Margin level hitting 30% ends
   your competition. This is non-negotiable.
3. **Risk Discipline (5%)** is a free, guaranteed 5 points if you never breach the
   leverage/margin/concentration thresholds — which many competitors will.

The optimum is *calibrated aggression*: enough return to rank, capped so drawdown
stays low and a stop-out is unreachable. This is not in tension with the
Compendium's discipline — it **depends** on it. "Survive first" (Compendium Part I)
is the precondition for scoring at all.

## What the optimiser found

`scripts/optimize_score.py` runs our real engine at different volatility targets,
embeds each resulting equity curve in a simulated field of 60 competitors, and
computes the Final Score we'd actually receive. Representative result:

| vol target | Final Score | Return Rank | DD Rank | Sharpe Rank | our return | our maxDD | elim% |
|---|---|---|---|---|---|---|---|
| 0.10 (Sharpe grind) | 80.6 | 72.3 | 100 | 100 | +9.3% | 0.03% | 0% |
| 0.20 | 86.9 | 81.3 | 100 | 100 | +19.5% | 0.07% | 0% |
| **0.35 (chosen)** | **88.9** | **84.1** | 100 | 100 | +24.7% | 0.08% | 0% |
| 0.50 – 1.00 | 88.9 | 84.1 | 100 | 100 | +24.7% | 0.08% | 0% |

Two findings:

- **Moving off the Sharpe-grind matters:** 0.10 → 0.35 lifts Final Score 80.6 →
  88.9, almost entirely through Return Rank (72 → 84), exactly as the 70% weight
  predicts.
- **It plateaus, by design.** Above 0.35 the score stops rising because the
  **hard leverage cap (12x) and gross cap saturate** — the risk wall refuses to
  take more risk. So we capture the available return while the caps keep drawdown
  rank and survival pinned at 100% and elimination at 0%. The system literally
  cannot wander into the dangerous zone.

The chosen posture: `target_annual_vol = 0.35`, `hard_max_leverage = 12x`,
`daily_drawdown_halt = 10%`, crypto budget 15%, single-instrument ≤ 40%,
net-directional ≤ 85%.

## How each score component is attacked

- **Return (70%)** — the diversified three-strategy book (gold/silver reversion,
  FX momentum, crypto relative-value) run at vol target 0.35, vol-targeted and
  inverse-vol weighted. Return-seeking but diversified.
- **Drawdown (15%)** — the 10% circuit-breaker, modest leverage, and
  diversification keep realised drawdown tiny relative to a 70%-return field that
  over-levers.
- **Sharpe (10%)** — the AI overlay + vol-targeting smooth the 15-minute return
  stream; we comfortably clear the 8-observation minimum, so no Sharpe-Rank cap.
- **Risk Discipline (5%)** — every threshold is capped instantaneously well
  inside the rule lines, so Risk Discipline stays at the full 100 every round. A
  small weight, but free and uncontested.

## Honest caveats (these matter)

- **No one can guarantee a win.** The score is *relative* to unknown competitors
  in *real* markets. What is engineered here is the right posture and exact
  rule-alignment — not a promised outcome.
- The optimisation uses a **simulated** field and our research-scenario structure.
  It identifies *how much risk to take* for this scoring function under a
  no-liquidation constraint; it does not predict real P&L.
- Our strategies' **real edge is unknown until live data**. If the live edge is
  weak, the disciplined low-drawdown posture still defends Drawdown/Sharpe/
  Discipline (45% of the score combined) and, crucially, keeps us **alive and
  un-eliminated** to compete every round — which on a rank basis, as the field
  thins through forced liquidations, is itself a strong position.
- Leverage is a double-edged sword (Compendium 1.4). We use it deliberately and
  capped, never near the 30x line.

## The one-line thesis

> Take calibrated, diversified, return-seeking risk — bounded so hard that
> elimination is impossible and discipline is perfect — and let the field's
> over-leveraged blow-ups thin the ranks around us. Survive first; score second.
