# Research Notes — Strategy Book & Drivers

"Research done, not started." This distils the *Trader's Compendium* (FX · Gold ·
Silver · Crypto) into the specific edges and risk choices encoded in `signals/`,
`portfolio/`, and `risk/`. Build week is for **testing** these, not learning them.

## Guiding thesis (why this book, for this metric)

The leaderboard ranks **risk-adjusted return (Sharpe) over ~5 days**, which is
mostly noise. Half the field self-eliminates on leveraged directional crypto.
The reliable path to the Top 25 is a **low-volatility, market-neutral-leaning
book of many small, uncorrelated wins**. Every strategy below is chosen because
it is either market-neutral or volatility-targeted, and because its returns are
weakly correlated with the others — which is where risk-adjusted return is
manufactured.

## The strategy book

### 1. Gold/silver ratio mean-reversion — CORE (market-neutral)
- **Edge.** Gold and silver share monetary drivers (the dollar, real rates,
  safe-haven flows). Their *ratio* (gold ÷ silver) is well studied and
  mean-reverts on short horizons. Fade stretches: short the rich metal, long the
  cheap one — a dollar-neutral pair that earns from convergence, not direction.
- **Why it fits.** Low volatility, near-zero net market exposure: exactly what a
  Sharpe ranking rewards. Silver is the more volatile leg (industrial + monetary
  demand), so the ratio does move — giving the trade something to converge on.
- **Code.** `signals/gold_silver_ratio.py` (z-score vs rolling window, no-trade band).

### 2. Cross-asset FX time-series momentum — CORE (diversified)
- **Edge.** Currencies trend on rate differentials and macro flows. Time-series
  momentum across several horizons, applied to a basket of majors, is a robust,
  decades-documented effect. Each pair is later vol-targeted so it contributes
  equal risk; diversification across lowly-correlated pairs is "free Sharpe".
- **Why it fits.** Many small independent bets > one big directional bet.
- **Code.** `signals/fx_momentum.py` (multi-lookback, vol-normalised, `tanh`-squashed).

### 3. Crypto relative-value (BTC vs ETH) — SATELLITE (tightly capped)
- **Edge.** Trade the *spread* between BTC and ETH returns, not outright crypto
  direction. Far less explosive than a leveraged directional bet — the failure
  mode that eliminates teams. Fade divergence expecting partial convergence.
- **Why it fits.** Keeps crypto's high volatility as a *small* diversifying
  sleeve. The risk wall independently caps crypto gross at the configured budget
  (~15%), so even a wrong signal cannot dominate the book.
- **Code.** `signals/crypto_relval.py` + hard cap in `risk/risk_wall.py`.

### 4. Claude risk governor — OVERLAY (not a trade source)
- **Role.** Reads recent market state, classifies the regime (risk-on / off /
  stress), and outputs **risk-budget multipliers** per asset class — scaling
  down in chaos, up in calm. It never chooses instruments or directions.
- **Why it fits.** It's the pitch differentiator *and* a real edge: a reasoning
  layer that decides *how much* risk to take, governed by a deterministic wall.
- **Code.** `ai_layer/` (Pydantic-validated verdict, conservative fallback).

## Cross-asset price drivers (the "why" behind the signals)

| Driver | FX | Gold | Silver | Crypto |
|---|---|---|---|---|
| Real interest rates | dominant | dominant (no yield → opportunity cost) | dominant | rising influence via liquidity |
| US dollar | the pair itself | inverse | inverse | inverse-ish |
| Risk sentiment | safe-haven vs carry | safe haven | mixed (haven + industrial) | risk asset |
| Inflation expectations | via rate path | hedge ↑ | hedge ↑ | contested |
| Industrial / growth | commodity FX | minor | **major** (solar, electronics) | n/a |
| Idiosyncratic | rate decisions, data | central-bank buying | thin-market flows | halving, regulation, adoption, hacks |

The **correlation trap** (Compendium, Part VI): a weak dollar can lift FX, gold,
silver and crypto *together*. Holding all four long looks diversified but is one
macro bet. Portfolio construction therefore weights by inverse volatility and
checks return correlation; the risk wall caps each class so no single driver can
dominate.

## Portfolio construction (engineering the Sharpe)
1. **Inverse-vol weighting** across symbols → balanced risk contribution.
2. **Portfolio vol target** (`RISK_TARGET_ANNUAL_VOL`, default 10%) → the lever
   that most directly moves the ranking metric.
3. **Per-asset budgets** advisory in the constructor, **enforced hard** in the wall.

## The overfitting guard
Only ~5 days of live data judge us. A backtest-optimised strategy will likely
underperform a simpler, robust one out of sample. We **prefer stable, defensible
parameters** (round windows, modest entry bands) over fitted ones. When in doubt,
choose the simpler model.

## The one word the whole Compendium reduces to
**Discipline.** Analysis finds the opportunity; discipline — sizing every
position, honouring every stop, capping every class, surviving every drawdown —
is what keeps the system in the game long enough to capture it. The risk wall is
that discipline made deterministic.
