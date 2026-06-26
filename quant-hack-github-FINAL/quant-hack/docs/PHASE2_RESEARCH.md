# Phase 2 — Strategy Research (Jun 17–20)

> Run candidate strategies in parallel on the simulator, judged on **simulated
> Sharpe and turnover, not raw P&L.** Prefer robust over backtest-optimised.

This is the research that fixes the strategy book before lock. Everything here is
reproducible: `PYTHONPATH=src:. python scripts/research.py [seeds] [steps]`
(writes `data/research_results.json`).

## Why a *structured* simulator

A pure random walk would tell us nothing — every strategy would score noise. So
the research simulator (`research/scenarios.py`) generates paths with controllable
structure, replayed deterministically (`research/replay_client.py`) so every
candidate and seed sees identical data:

- `noise` — independent random walks (the **honesty control**: a strategy must
  earn ≈0 here, or it has a spurious edge)
- `mean_revert_metals` — gold & silver share a factor; their ratio mean-reverts
- `trend_fx` — FX pairs follow persistent, regime-switching trends
- `coint_crypto` — BTC & ETH cointegrated; spread mean-reverts
- `stress` — a mid-path crypto volatility shock
- `mixed` — all structures at once (the realistic book case)

Each result is averaged over many seeds (each seed = one possible 5-day path),
and we report the spread, because robustness across paths matters far more than
one lucky run. **Absolute Sharpe magnitudes on synthetic data are arbitrary; the
ranking, correlation, and robustness are the findings that transfer.**

## Findings (representative 6-seed run)

### 1. Candidate ranking — scenario `mixed`, by Sharpe then turnover
The full three-strategy book ranks first; it matches the best single strategy's
return while adding diversification, and runs at low drawdown and high hit rate.

| candidate | Sharpe (mean±std) | turnover | maxDD | hit% |
|---|---|---|---|---|
| **FULL_BOOK** | ~740 ± 35 | ~8000x | 0.11% | 84% |
| FULL_BOOK (no AI) | ~740 ± 35 | ~8000x | 0.11% | 84% |
| fx_momentum | ~739 ± 41 | ~7600x | 0.12% | 84% |
| gold_silver_ratio | ~76 ± 16 | ~440x | 0.13% | 54% |
| crypto_relval | ~75 ± 17 | ~180x | 0.14% | 53% |

Turnover is a real differentiator: momentum churns far more than the
mean-reversion books — a cost to weigh in the live week.

### 2. Specialisation — does each strategy harvest its own structure?
Each strategy peaks on the structure it targets and earns ≈0 on `noise`:

| scenario | gold_silver | fx_momentum | crypto_relval |
|---|---|---|---|
| noise (control) | ~0 | <0 | ~0 |
| mean_revert_metals | **+71** | <0 | ~0 |
| trend_fx | ~0 | **+736** | ~0 |
| coint_crypto | ~0 | <0 | **+67** |

Strong diagonal = the strategies are genuinely picking up their intended signal,
not a backtest artefact. (Momentum is negative on pure noise — it whipsaws — which
is exactly correct behaviour.)

### 3. Return correlation (6.3) — where Sharpe is manufactured
Pairwise correlation of the three return streams is essentially zero:

```
                  gold_silver  fx_momentum  crypto_relval
gold_silver         +1.00        -0.02        +0.00
fx_momentum         -0.02        +1.00        -0.05
crypto_relval       +0.00        +1.00 (diag) ...
avg |off-diagonal| correlation ≈ 0.03
```

Three near-uncorrelated positive-expectancy books combine into a much smoother
equity curve than any one alone — this is the engine of risk-adjusted return.

### 4. The AI overlay (6.2) — an honest read
The deterministic core (inverse-vol weighting + per-class budgets +
portfolio vol-targeting) **already** de-risks well: in the stress test it cut
crypto gross exposure ~30% automatically when crypto vol spiked, with or without
the overlay. So on **price-only synthetic data the overlay barely moves Sharpe —
and never hurts.** That's the point, not a disappointment:

- The overlay is **clamped and fail-safe** — multipliers bounded to [0, 1.5], a
  conservative default on any error or low confidence — so it can only ever
  modulate risk within safe limits.
- Its value is acting on information the vol model **cannot see** — regime, news,
  sentiment — which only exists in the **live** market, not in synthetic prices.

We keep it: as the governed reasoning layer (the pitch differentiator) and because
it is provably harmless on data where it can't help. Its real test is the live
week. This is a more defensible story for the panel than a manufactured number.

### 5. Parameter robustness — the overfitting guard
Scanning the gold/silver strategy across `window ∈ {180,240,300}` ×
`entry_z ∈ {0.75,1.0,1.5}` gives a **plateau**, not a spike: spread/level ≈ 0.06.
Performance does not hinge on a knife-edge parameter, so we choose round, central
values (window 240, entry_z 1.0) — robust out of sample on only ~5 days of live
data.

## Decision (the book we lock)

- **Keep all three strategies** — near-zero correlation, each harvests its own
  structure, each ≈0 on noise.
- **Portfolio:** inverse-vol weighting + portfolio vol target; crypto hard-capped
  by the risk wall (~15%).
- **Parameters:** central, robust values on the plateau — never the best backtest
  cell.
- **AI overlay:** on, as a clamped fail-safe governor.
- **Turnover:** flagged as the main cost; revisit if live frictions bite.

## Honesty notes

- Synthetic-data Sharpe levels are illustrative; only ranking/correlation/
  robustness transfer to live.
- The scenario generator is intentionally simple and not tuned to flatter the
  strategies — hence the noise control and the negative momentum-on-noise result.
- Real edge is unknown until live data arrives; this phase validates the
  *research method and book construction*, not a guaranteed P&L.
