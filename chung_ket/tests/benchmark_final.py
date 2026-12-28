"""Phase 6 Automated Verification & Full Benchmark across ALL Final Round Datasets.

Tests:
1. All datasets in ./data/dataset-FinalHackathon-main/ across all 3 direction modes
   (all_one_way, per_set_one_way, free_180) with auto-proposed limits.
2. Explicit user constraints (max_table_length=6000, max_plies_per_spread=50, max_sets_per_marker=6).
3. Manual lock + re-nest flow & secondary single-marker mode (user_input & auto_suggest).
4. Verifies 100% PASS rate on backend/validator.py (eps = 0.01 mm).
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.planner import run_cut_order_plan, run_single_marker  # noqa: E402
from backend.spade_engine import renest_with_locked  # noqa: E402
from backend.validator import validate_cutting_plan  # noqa: E402

DATA_DIR = ROOT / "data" / "dataset-FinalHackathon-main"


def main() -> int:
    files = sorted(DATA_DIR.glob("*.json"))
    print(f"Found {len(files)} datasets in {DATA_DIR}\n")

    rows: list[str] = []
    header = (
        f"{'Dataset':24s} | {'Mode':15s} | {'Plans':5s} | {'Best Eff (%)':12s} | "
        f"{'Total Fabric (m)':16s} | {'Markers':7s} | {'Spreads':7s} | {'Runtime (s)':11s} | {'Validator':9s}"
    )
    sep = "-" * len(header)
    print(header)
    print(sep)

    total_runs = 0
    total_passed = 0
    failures: list[str] = []

    # 1. All datasets x all 3 direction modes (default auto-proposed limits)
    for fpath in files:
        inp = json.loads(fpath.read_text(encoding="utf-8"))
        for dm in ("all_one_way", "per_set_one_way", "free_180"):
            total_runs += 1
            t0 = time.perf_counter()
            try:
                res = run_cut_order_plan(
                    inp=inp,
                    direction_mode=dm,
                    fast_time_sec=0.45,
                    polish_time_sec=1.2,
                )
                wall = time.perf_counter() - t0
                plans = res["plans"]
                # Re-verify every plan independently via validate_cutting_plan
                all_valid = True
                for p in plans:
                    chk = validate_cutting_plan(inp, p["official_output"], direction_mode=dm)
                    if not chk["valid"]:
                        all_valid = False
                        failures.append(f"{fpath.name} [{dm}] {p['plan_id']}: {chk['errors'][:2]}")

                best = next(p for p in plans if p["recommended"])
                m = best["metrics"]
                status = "PASS" if all_valid else "FAIL"
                if all_valid:
                    total_passed += 1
                line = (
                    f"{fpath.name:24s} | {dm:15s} | {len(plans):5d} | {m['overall_efficiency_pct']:11.2f}% | "
                    f"{m['total_fabric_m']:16.2f} | {m['num_markers']:7d} | {m['num_spreads']:7d} | "
                    f"{wall:10.2f}s | {status:9s}"
                )
                print(line, flush=True)
                rows.append(line)
            except Exception as exc:
                wall = time.perf_counter() - t0
                failures.append(f"{fpath.name} [{dm}] EXCEPTION: {exc}")
                print(f"{fpath.name:24s} | {dm:15s} |   ERR | {'—':>12s} | {'—':>16s} | {'—':>7s} | {'—':>7s} | {wall:10.2f}s | FAIL      ({exc})", flush=True)

    # 2. Explicit user-specified constraints test
    print("\n=== USER-SPECIFIED CONSTRAINTS TEST (max_table_length=6000, max_plies=50, max_sets=6) ===")
    for fname in ("228.json", "232161.json", "9968.json", "V3207-BLUE.json"):
        inp = json.loads((DATA_DIR / fname).read_text(encoding="utf-8"))
        total_runs += 1
        t0 = time.perf_counter()
        res = run_cut_order_plan(
            inp=inp,
            direction_mode="free_180",
            max_plies_per_spread=50,
            max_sets_per_marker=6,
            max_table_length=6000.0,
            fast_time_sec=0.45,
            polish_time_sec=1.2,
        )
        wall = time.perf_counter() - t0
        all_valid = True
        for p in res["plans"]:
            chk = validate_cutting_plan(
                inp,
                p["official_output"],
                direction_mode="free_180",
                max_plies_per_spread=50,
                max_sets_per_marker=6,
                max_table_length=6000.0,
            )
            if not chk["valid"]:
                all_valid = False
                failures.append(f"{fname} [constrained] {p['plan_id']}: {chk['errors'][:2]}")
        best = next(p for p in res["plans"] if p["recommended"])
        m = best["metrics"]
        if all_valid:
            total_passed += 1
        print(
            f"{fname:24s} | {'constrained':15s} | {len(res['plans']):5d} | {m['overall_efficiency_pct']:11.2f}% | "
            f"{m['total_fabric_m']:16.2f} | {m['num_markers']:7d} | {m['num_spreads']:7d} | "
            f"{wall:10.2f}s | {'PASS' if all_valid else 'FAIL':9s} (maxL={m['max_marker_length_mm']:.0f}mm)",
            flush=True,
        )

    # 3. Single-Marker (auto_suggest + user_input) & Manual Lock + Re-nest Test
    print("\n=== SINGLE-MARKER & MANUAL LOCK + RE-NEST VERIFICATION ===")
    inp_test = json.loads((DATA_DIR / "9968.json").read_text(encoding="utf-8"))
    for smode, ratio in (("auto_suggest", None), ("user_input", {"S": 1, "M": 2, "L": 1, "XL": 1})):
        total_runs += 1
        sres = run_single_marker(
            inp=inp_test,
            mode=smode,
            ratio=ratio,
            direction_mode="per_set_one_way",
            time_limit_sec=1.2,
        )
        ok = bool(sres["validation"]["valid"])
        if ok:
            total_passed += 1
        else:
            failures.append(f"single_marker [{smode}]: {sres['validation']['errors'][:2]}")
        print(
            f"9968.json single ({smode:12s}): ratio={sres['ratio']} | L={sres['length_m']:.3f}m | eff={sres['efficiency_pct']:.2f}% | {'PASS' if ok else 'FAIL'}",
            flush=True,
        )

    # Manual lock first 3 pieces + re-nest remaining
    total_runs += 1
    pls = sres["ui_placements"]
    locked_flags = [i < 3 for i in range(len(pls))]
    rres = renest_with_locked(
        inp=inp_test,
        placements=pls,
        locked_flags=locked_flags,
        direction_mode="per_set_one_way",
        time_limit_sec=1.5,
    )
    locked_preserved = all(rres["placements"][i]["vertices"] == pls[i]["vertices"] for i in range(3))
    rn_ok = bool(rres["validation"]["valid"]) and locked_preserved
    if rn_ok:
        total_passed += 1
    else:
        failures.append(f"renest_with_locked: valid={rres['validation']['valid']}, locked_ok={locked_preserved}, errs={rres['validation']['errors'][:2]}")
    print(
        f"9968.json lock(3)+renest: L={rres['length_m']:.3f}m | eff={rres['efficiency_pct']:.2f}% | locked_immovable={locked_preserved} | {'PASS' if rn_ok else 'FAIL'}",
        flush=True,
    )

    print(f"\nSUMMARY: {total_passed}/{total_runs} PASSED ({total_passed / max(1, total_runs) * 100:.1f}%)")
    if failures:
        print("FAILURES:")
        for f in failures:
            print("  -", f)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
