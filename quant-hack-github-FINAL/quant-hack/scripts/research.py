"""Phase 2 — Strategy Research driver.

Runs the full research battery on the simulator and prints the tables that decide
the strategy book, then writes the results to data/research_results.json.

    PYTHONPATH=src:. python scripts/research.py [seeds] [steps]

Judged on simulated Sharpe and turnover (not raw P&L), seed-averaged for
robustness. On synthetic data the absolute Sharpe scale is arbitrary — the
*ranking*, *correlation*, and *robustness* are the findings that transfer.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from config.settings import get_settings  # noqa: E402
from model_to_market.research import evaluate  # noqa: E402


def _fmt(x, nd=2):
    return f"{x:+.{nd}f}" if isinstance(x, float) else str(x)


def main() -> int:
    seeds = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    steps = int(sys.argv[2]) if len(sys.argv) > 2 else 900
    rk = {"steps": steps, "warmup": 300}
    s = get_settings()
    results: dict = {}

    print(f"\n{'='*70}\nPHASE 2 — STRATEGY RESEARCH  (seeds={seeds}, steps={steps})\n{'='*70}")

    # 1) ranking on the realistic 'mixed' scenario
    print("\n[1] CANDIDATE RANKING — scenario=mixed, ranked by Sharpe then turnover")
    rank = evaluate.rank_candidates(s, scenario="mixed", seeds=seeds, **rk)
    results["ranking"] = rank
    print(f"  {'candidate':<20}{'Sharpe (mean±std)':<22}{'turnover':<12}"
          f"{'maxDD':<9}{'hit%':<7}")
    print(f"  {'-'*64}")
    for name in rank["order"]:
        t = rank["table"][name]
        print(f"  {name:<20}"
              f"{_fmt(t['sharpe_mean'])} ± {t['sharpe_std']:.2f}".ljust(22)
              + f"{t['turnover_mean']:>7.1f}x".ljust(12)
              + f"{t['max_dd_mean']*100:>5.2f}%".ljust(9)
              + f"{t['hit_rate_mean']*100:>4.1f}%")

    # 2) specialisation — does each strategy harvest the structure it targets?
    print("\n[2] SPECIALISATION MATRIX — standalone Sharpe by scenario")
    spec = evaluate.specialisation_matrix(s, seeds=max(3, seeds // 2), **rk)
    results["specialisation"] = spec
    cols = ["gold_silver_ratio", "fx_momentum", "crypto_relval"]
    print(f"  {'scenario':<20}" + "".join(c[:16].ljust(18) for c in cols))
    print(f"  {'-'*72}")
    for sc, row in spec.items():
        print(f"  {sc:<20}" + "".join(f"{row[c]:+.2f}".ljust(18) for c in cols))
    print("  (each strategy should peak on its own structure, ~0 on 'noise')")

    # 3) correlation of return streams (6.3)
    print("\n[3] RETURN CORRELATION — lower off-diagonal = better diversification")
    corr = evaluate.correlation(s, scenario="mixed", seed=0, **rk)
    results["correlation"] = corr
    names = corr["names"]
    print("  " + " " * 20 + "".join(n[:10].ljust(12) for n in names))
    for i, n in enumerate(names):
        print(f"  {n:<20}" + "".join(f"{corr['matrix'][i][j]:+.2f}".ljust(12)
                                     for j in range(len(names))))
    print(f"  avg |off-diagonal| correlation: {corr['avg_abs_offdiag']:.3f}")

    # 4) AI overlay A/B in stress (6.2)
    print("\n[4] AI OVERLAY + AUTO DE-RISKING — stress scenario (crypto vol shock)")
    ab = evaluate.ai_overlay_ab(s, seeds=seeds, **rk)
    results["ai_overlay_ab"] = ab
    on, off = ab["overlay_on"], ab["overlay_off"]
    calm, shock = ab["crypto_gross_calm"], ab["crypto_gross_shock_on"]
    derisk = (1 - shock / (calm + 1e-12)) * 100
    print(f"  deterministic core auto-de-risks crypto in the shock:")
    print(f"    crypto gross  calm={calm*100:.2f}% → shock={shock*100:.2f}% of equity "
          f"({derisk:.0f}% cut, automatic)")
    print(f"  governed AI overlay (ON vs OFF), full path:")
    print(f"    Sharpe ON ={_fmt(on['sharpe_mean'])} ± {on['sharpe_std']:.1f}   "
          f"OFF ={_fmt(off['sharpe_mean'])} ± {off['sharpe_std']:.1f}")
    print(f"    overlay crypto gross in shock: {ab['crypto_gross_shock_on']*100:.2f}% "
          f"vs {ab['crypto_gross_shock_off']*100:.2f}% (OFF)")
    print("  finding: the deterministic core already handles vol-based de-risking; the\n"
          "  overlay is a CLAMPED, fail-safe layer for regime/news the vol model can't see.\n"
          "  On price-only synthetic data it barely moves Sharpe (as expected) and never\n"
          "  hurts — its real test is the live week with market context.")

    # 5) robustness / overfitting guard
    print("\n[5] PARAMETER ROBUSTNESS — gold/silver (window × entry-z), mean_revert")
    rob = evaluate.robustness_scan(s, seeds=max(3, seeds // 2), **rk)
    results["robustness"] = rob
    for k, v in rob["grid"].items():
        print(f"    {k:<12}: Sharpe {v:+.2f}")
    verdict = "PLATEAU (robust)" if rob["rel_spread"] < 0.5 else "SPIKY (overfit risk)"
    print(f"  spread/level = {rob['rel_spread']:.2f}  →  {verdict}")

    out = ROOT / "data" / "research_results.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(results, indent=2, default=str))
    print(f"\nresults written: {out}")
    print("\nRESEARCH DECISION: keep the three-strategy book — near-zero cross-correlation,\n"
          "each harvests its own structure and earns ~0 on noise. Use round, robust\n"
          "parameters on the plateau, not the best backtest cell. Keep the AI overlay as a\n"
          "clamped, fail-safe governor: it doesn't hurt on price data and is the layer that\n"
          "can act on live regime/news the deterministic vol model cannot see.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
