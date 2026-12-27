#!/usr/bin/env python3
"""Full end-to-end Cut Order Planning benchmark across all 11 official Finals datasets.
Validates every single dataset's winning plan (and >=3 candidate plans) via validator.py
and computes the official Section 7 combined multi-dataset utilization & independent spreads."""
from __future__ import annotations

import argparse
import glob
import json
import os
from pathlib import Path
import time

from executor import HttpClusterExecutor, LocalExecutor
from planner import solve_cutting_plan
from validator import aggregate_multi_dataset, validate_cutting_plan

REPO_ROOT = Path(__file__).resolve().parent
DATASET_DIR = str(REPO_ROOT / "data" / "dataset-FinalHackathon-main")


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--mode", default="free_180", choices=("all_one_way", "set_one_way", "free_180"))
    p.add_argument("--coarse-sec", type=float, default=2.5)
    p.add_argument("--polish-sec", type=float, default=10.0)
    p.add_argument("--concurrent", type=int, default=2)
    p.add_argument("--threads-per-job", type=int, default=2)
    p.add_argument("--workers", type=str, default="")
    p.add_argument("--out-dir", type=str, default=str(REPO_ROOT / "bench_cop_out"))
    a = p.parse_args()

    os.makedirs(a.out_dir, exist_ok=True)
    local_ex = LocalExecutor(max_concurrent=a.concurrent, threads_per_job=a.threads_per_job)
    if a.workers.strip():
        ex = HttpClusterExecutor([u.strip() for u in a.workers.split(",") if u.strip()], local_fallback=local_ex, include_local=True)
    else:
        ex = local_ex

    files = sorted(glob.glob(os.path.join(DATASET_DIR, "*.json")))
    print(f"=== Full Cut Order Planning Benchmark ({len(files)} datasets, mode={a.mode}, coarse={a.coarse_sec}s, polish={a.polish_sec}s) ===")
    print(f"{'Dataset':<23} {'Plans':>5} {'Mk':>2} {'Spd':>3} {'MaxSet':>6} {'MaxL m':>6} {'Util%':>7} {'Fab m':>8} {'Uniq':>4} {'Sec':>5} {'Val'}")
    print("-" * 90)

    val_results = []
    t_all = time.perf_counter()
    for path in files:
        name = os.path.basename(path)
        inp = json.loads(open(path, encoding="utf-8").read())
        res = solve_cutting_plan(
            inp,
            mode=a.mode,
            executor=ex,
            coarse_sec=a.coarse_sec,
            polish_budget_sec=a.polish_sec,
            n_candidates=5,
        )
        bp = res["best_plan"]
        assert bp is not None, f"{name}: no valid plan!"
        # Independent fresh validation pass
        val = validate_cutting_plan(inp, bp["output_json"], mode=a.mode, check_order=True, elapsed_sec=res["elapsed_sec"])
        val_results.append(val)
        k = val["kpis"]
        open(os.path.join(a.out_dir, name), "w", encoding="utf-8").write(json.dumps(bp["output_json"]))
        print(
            f"{name:<23} {len(res['plans']):>5} {k['num_markers']:>2} {k['independent_spreads']:>3} "
            f"{k['max_marker_sets']:>6} {k['max_marker_len_m']:6.2f} {k['overall_util_pct']:6.2f}% "
            f"{k['total_fabric_m']:8.2f} {res['unique_markers_solved']:>4} {res['elapsed_sec']:5.1f} "
            f"{'PASS' if val['valid'] else 'FAIL'}"
        )

    agg = aggregate_multi_dataset(val_results)
    print("-" * 90)
    print(
        f"OFFICIAL SECTION 7 AGGREGATE: {agg['valid_datasets']}/{agg['total_datasets']} VALID | "
        f"Combined Util = {agg['combined_util_pct']:.2f}% | Total Fabric = {agg['total_fabric_m']:.2f} m | "
        f"Total Markers = {agg['total_markers']} | Total Independent Spreads = {agg['total_independent_spreads']} | "
        f"Wall = {time.perf_counter() - t_all:.1f}s"
    )


if __name__ == "__main__":
    main()
