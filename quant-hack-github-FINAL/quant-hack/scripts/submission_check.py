"""Pre-lock submission gate (Phase 3, "submit early").

Runs the full readiness checklist that must be green BEFORE the strategy lock
(21 Jun, 22:00). On success it freezes a content-hashed lock manifest so the
submitted codebase is identified and immutable for the five-day live week.

    PYTHONPATH=src:. python scripts/submission_check.py

Exits non-zero (and does NOT write a lock manifest) if any gate fails.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from config.settings import get_settings  # noqa: E402
from model_to_market.core import (MAX_LEVERAGE, STOP_OUT_LEVEL, UNIVERSE,  # noqa: E402
                                  AssetClass)


def _run(cmd: list[str]) -> tuple[bool, str]:
    env_cmd = ["env", f"PYTHONPATH={ROOT/'src'}:{ROOT}", *cmd]
    p = subprocess.run(env_cmd, cwd=ROOT, capture_output=True, text=True)
    tail = (p.stdout + p.stderr).strip().splitlines()[-1:] or [""]
    return p.returncode == 0, tail[0]


def _codebase_hash() -> str:
    h = hashlib.sha256()
    for f in sorted(ROOT.rglob("*.py")):
        if "__pycache__" in f.parts or f.parts[-2:][0] == "tests":
            continue
        h.update(f.relative_to(ROOT).as_posix().encode())
        h.update(f.read_bytes())
    return h.hexdigest()[:16]


def _rules_compliance() -> tuple[bool, list[str]]:
    s = get_settings()
    rl = s.risk
    checks = []
    # instrument scope: exactly 15 (8 FX, 2 metals, 5 crypto)
    n_fx = sum(1 for a in UNIVERSE.values() if a == AssetClass.FX)
    n_metal = sum(1 for a in UNIVERSE.values() if a in (AssetClass.GOLD, AssetClass.SILVER))
    n_crypto = sum(1 for a in UNIVERSE.values() if a == AssetClass.CRYPTO)
    checks.append((len(UNIVERSE) == 15 and n_fx == 8 and n_metal == 2 and n_crypto == 5,
                   f"instrument scope = {len(UNIVERSE)} ({n_fx} FX, {n_metal} metals, {n_crypto} crypto)"))
    # leverage hard cap safely below the 28x discipline line
    checks.append((rl.hard_max_leverage <= 28.0,
                   f"hard leverage cap {rl.hard_max_leverage:.0f}x ≤ 28x discipline line"))
    # margin-level buffer well above the 30% stop-out (elimination)
    checks.append((rl.min_margin_level > STOP_OUT_LEVEL,
                   f"min margin level {rl.min_margin_level:.2f} > {STOP_OUT_LEVEL:.2f} stop-out"))
    # concentration caps inside the rule thresholds (90% / 95%)
    checks.append((rl.max_single_instrument_frac <= 0.90,
                   f"single-instrument cap {rl.max_single_instrument_frac:.0%} ≤ 90%"))
    checks.append((rl.max_net_directional_frac <= 0.95,
                   f"net-directional cap {rl.max_net_directional_frac:.0%} ≤ 95%"))
    # score-aware: not a Sharpe-only grind (70% of score is return)
    checks.append((rl.target_annual_vol >= 0.20,
                   f"vol target {rl.target_annual_vol:.2f} (return-seeking for 70% return weight)"))
    ok = all(c for c, _ in checks)
    return ok, [m for _, m in checks]


def main() -> int:
    s = get_settings()
    print(f"\n{'='*72}\nSUBMISSION READINESS GATE — {s.participant_name}\n{'='*72}")

    print("\n[A] Rules compliance")
    rules_ok, msgs = _rules_compliance()
    for m in msgs:
        print(f"    • {m}")

    print("\n[B] Test suite")
    tests_ok, tail = _run([sys.executable, "-m", "pytest", "-q"])
    print(f"    {tail}")

    print("\n[C] Chaos checklist")
    chaos_ok, _ = _run([sys.executable, "scripts/chaos_test.py"])
    print(f"    chaos suite {'PASSED' if chaos_ok else 'FAILED'}")

    print("\n[D] Crash recovery")
    recov_ok, _ = _run([sys.executable, "scripts/crash_recovery_test.py"])
    print(f"    crash-recovery {'PASSED' if recov_ok else 'FAILED'}")

    all_ok = rules_ok and tests_ok and chaos_ok and recov_ok
    print(f"\n{'='*72}")
    if all_ok:
        manifest = {
            "participant": s.participant_name,
            "locked_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "codebase_hash": _codebase_hash(),
            "mode_for_live": "live",
            "instruments": list(UNIVERSE.keys()),
            "max_leverage": MAX_LEVERAGE,
            "stop_out_level": STOP_OUT_LEVEL,
            "risk_posture": {
                "target_annual_vol": s.risk.target_annual_vol,
                "hard_max_leverage": s.risk.hard_max_leverage,
                "daily_drawdown_halt": s.risk.daily_drawdown_halt,
                "min_margin_level": s.risk.min_margin_level,
            },
            "gates": {"rules": rules_ok, "tests": tests_ok,
                      "chaos": chaos_ok, "crash_recovery": recov_ok},
        }
        out = ROOT / "data" / "SUBMISSION_MANIFEST.json"
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(manifest, indent=2))
        print(f"READY TO LOCK ✅   codebase hash {manifest['codebase_hash']}")
        print(f"manifest frozen: {out}")
        print("Submit hours early — a calm submission beats a buzzer-beat one.")
    else:
        print("NOT READY ❌ — fix the failing gate(s) above before locking.")
    print(f"{'='*72}\n")
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
