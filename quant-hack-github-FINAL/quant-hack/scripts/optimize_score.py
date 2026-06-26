"""Optimise our risk posture against the OFFICIAL Final Score.

Sweeps the portfolio volatility target (the main return/risk lever) and, for each
setting, runs our real engine across seeds on a realistic scenario, embeds the
resulting equity curve in a simulated competitor field, and computes the Final
Score we would actually receive (70% Return · 15% Drawdown · 10% Sharpe · 5% Risk
Discipline). Picks the posture with the highest expected Final Score.

    PYTHONPATH=src:. python scripts/optimize_score.py [seeds] [steps]

HONEST CAVEAT: this optimises against the formula given assumptions about the
field and on synthetic data with our research-scenario structure. It identifies
the right *posture* (how much risk to take for a 70%-return-weighted score under a
no-liquidation constraint); it cannot promise a result against real, unknown
competitors in real markets.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from config.settings import RiskLimits, Settings  # noqa: E402
from model_to_market.research import evaluate, scenarios, score  # noqa: E402

SAMPLE_EVERY = 15          # 15 steps ≈ one 15-minute bar
FIELD_SIZE = 60            # simulated competitors
FIELDS_PER_SEED = 25       # Monte-Carlo fields per equity curve


def _posture(vol_target: float) -> Settings:
    base = RiskLimits()
    risk = base.model_copy(update={"target_annual_vol": vol_target})
    return Settings(mode="mock", risk=risk)


def evaluate_posture(vol_target: float, scenario: str, seeds: int,
                     steps: int, warmup: int) -> dict:
    s = _posture(vol_target)
    finals, rets, dds, srs, rrs, drs, shrs, elim = ([] for _ in range(8))
    for seed in range(seeds):
        prices = scenarios.generate(scenario, T=warmup + steps + 50, seed=seed)
        res = evaluate.run_once(prices, [evaluate.gs(), evaluate.fx, evaluate.cr],
                                s, use_ai=True, warmup=warmup, steps=steps)
        equity = np.asarray(res.equity_curve, dtype=float)
        eliminated = not score.survives(equity)        # our hard caps => survives
        rng = np.random.default_rng(1000 + seed)
        for _ in range(FIELDS_PER_SEED):
            field = score.synthetic_field(FIELD_SIZE, equity.size, rng)
            sb = score.final_score_in_field(equity, field, SAMPLE_EVERY,
                                            risk_discipline=100.0,
                                            eliminated=eliminated)
            finals.append(sb.final_score)
            rrs.append(sb.return_rank); drs.append(sb.drawdown_rank)
            shrs.append(sb.sharpe_rank); elim.append(sb.eliminated)
        rets.append(score.official_return(equity))
        dds.append(score.official_maxdd(equity))
        srs.append(score.official_sharpe(equity, SAMPLE_EVERY)[0])
    return {
        "vol_target": vol_target,
        "final_score_mean": float(np.mean(finals)),
        "final_score_std": float(np.std(finals)),
        "return_rank": float(np.mean(rrs)),
        "drawdown_rank": float(np.mean(drs)),
        "sharpe_rank": float(np.mean(shrs)),
        "our_return_mean": float(np.mean(rets)),
        "our_maxdd_mean": float(np.mean(dds)),
        "elim_rate": float(np.mean(elim)),
    }


def main() -> int:
    seeds = int(sys.argv[1]) if len(sys.argv) > 1 else 4
    steps = int(sys.argv[2]) if len(sys.argv) > 2 else 600
    warmup = 300
    scenario = "mixed"
    grid = [0.10, 0.20, 0.35, 0.50, 0.70, 1.00]

    print(f"\n{'='*78}\nSCORE-AWARE POSTURE OPTIMISATION  (Final Score = "
          f"70% Return · 15% DD · 10% Sharpe · 5% Discipline)\n{'='*78}")
    print(f"scenario={scenario}  seeds={seeds}  steps={steps}  "
          f"field={FIELD_SIZE}x{FIELDS_PER_SEED}\n")
    print(f"  {'vol_tgt':<9}{'FinalScore':<14}{'RetRank':<9}{'DDRank':<9}"
          f"{'ShRank':<9}{'ourRet':<9}{'ourDD':<8}{'elim%':<6}")
    print(f"  {'-'*72}")

    rows = []
    for vt in grid:
        r = evaluate_posture(vt, scenario, seeds, steps, warmup)
        rows.append(r)
        print(f"  {vt:<9.2f}"
              f"{r['final_score_mean']:>6.1f} ± {r['final_score_std']:>4.1f}".ljust(14)
              + f"{r['return_rank']:>6.1f}".ljust(9)
              + f"{r['drawdown_rank']:>6.1f}".ljust(9)
              + f"{r['sharpe_rank']:>6.1f}".ljust(9)
              + f"{r['our_return_mean']*100:>+6.2f}%".ljust(9)
              + f"{r['our_maxdd_mean']*100:>5.2f}%".ljust(8)
              + f"{r['elim_rate']*100:>4.0f}%")

    best = max(rows, key=lambda r: r["final_score_mean"])
    out = ROOT / "data" / "score_optimization.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"grid": rows, "best": best}, indent=2))

    print(f"\n  → best expected Final Score at vol_target = {best['vol_target']:.2f} "
          f"(score {best['final_score_mean']:.1f})")
    print("\nREAD-OUT: with 70% of the score on RETURN, a near-zero-vol Sharpe grind is")
    print("under-powered. The optimum takes real return-seeking risk — but bounded so")
    print("drawdown rank stays high and (critically) we never approach the 30% stop-out")
    print("that would ELIMINATE us. Discipline isn't the opposite of scoring here; it is")
    print("the precondition for it. (Compendium Part I: survive first.)")
    print(f"\nresults written: {out}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
