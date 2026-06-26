# Shared Context — quick reference

The canonical numbers every chat is given (machine version: `shared_context.json`).

## Who / what
- **Participant:** Lanval Jerome O'Garro Jr
- **Capital:** $1,000,000 · **Max leverage:** 30x · **Stop-out:** 30% margin level
  → forced liquidation = **ELIMINATION**
- **Final Score:** `0.70·ReturnRank + 0.15·DrawdownRank + 0.10·SharpeRank + 0.05·RiskDiscipline`
- **Sharpe:** non-annualised, 15-minute equity returns (cap 50 if <8 obs)
- **Rounds:** R1 22 Jun · R2 23 Jun · R3 24 Jun · Finals 24–26 Jun (Risk Discipline
  resets each round)

## The 15 instruments
- **FX (8):** AUDUSD, EURCHF, EURGBP, EURUSD, GBPUSD, USDCAD, USDCHF, USDJPY
- **Metals (2):** XAUUSD, XAGUSD
- **Crypto (5):** BARUSD, BTCUSD, ETHUSD, SOLUSD, XRPUSD

## The book (don't deviate)
1. **Gold/Silver ratio mean-reversion** (XAUUSD/XAGUSD) — market-neutral, fade z>1.0
2. **Cross-asset FX momentum** (the 8 FX pairs) — multi-horizon, vol-normalised
3. **Crypto relative-value** (BTC vs ETH) — satellite, tightly capped, never directional
4. **AI regime overlay** — scales class budgets; not a trade source

## Risk posture (score-tuned, survival-bounded)
| Knob | Value |
|---|---|
| Portfolio vol target (annual) | 0.35 |
| Operating leverage | ~6x |
| **Hard leverage cap** | **12x** (vs 28x discipline line, 30x max) |
| Daily drawdown halt | 10% → flatten + 45-min cooldown |
| Single instrument | ≤ 40% of gross (rule line 90%) |
| Net directional | ≤ 85% of gross (rule line 95%) |
| Per-class budget | FX 45% · Gold 20% · Silver 20% · Crypto 15% |
| Per position | ≤ 50% of equity notional |
| Construction | inverse-vol weighting + portfolio vol target |

## The golden rule
**No order is placed until the Risk Guardian approves it.** The Guardian is a hard,
non-bypassable gate — even a perfect-looking trade is rejected if it breaches a cap.

## Discipline (Compendium)
Protect capital first · define the exit before the entry · respect leverage ·
match size to volatility · let probability work · never revenge-trade. One word:
**DISCIPLINE.**

## Why this wins the formula (honest version)
70% of the score is Return, so we are return-seeking — but the hard caps mean we
*plateau* at a safe risk level: we capture available return while Drawdown, Sharpe,
and Discipline (45% combined) stay strong and **elimination is impossible**. As
over-leveraged competitors get force-liquidated and drop out, a disciplined,
un-eliminated, competitively-returning account rises on a rank basis. *No win is
guaranteed* — the score is relative to unknown competitors in real markets — but
this is the posture that maximises expected Final Score under the survival constraint.
