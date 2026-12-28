#!/usr/bin/env python3
"""Unit & integration tests for Cut Order Planner (planner.py), LocalExecutor,
and HttpClusterExecutor + worker.py."""
from __future__ import annotations

import copy
import glob
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from executor import HttpClusterExecutor, LocalExecutor
from planner import DatasetStats, _verify_decomp, generate_candidate_plans, solve_cutting_plan
from validator import validate_cutting_plan

DATASET_DIR = str(Path(__file__).resolve().parent / "data" / "dataset-FinalHackathon-main")


def test_layer1_all_11_and_tricky_orders() -> None:
    files = sorted(glob.glob(os.path.join(DATASET_DIR, "*.json")))
    assert len(files) == 11
    t0 = time.perf_counter()
    for p in files:
        name = os.path.basename(p)
        inp = json.loads(open(p, encoding="utf-8").read())
        st = DatasetStats(inp)
        plans = generate_candidate_plans(st, n_candidates=6)
        assert len(plans) >= 3, f"{name}: got only {len(plans)} plans"
        for ps in plans:
            assert _verify_decomp(st.order, ps.markers), f"{name}: bad decomp {ps.markers}"
        top = plans[0]
        desc = " + ".join(f"{pl}x{dict(r)}" for r, pl in top.markers)
        print(f"  [L1] {name:<23} {len(plans)} plans | top1 ({len(top.markers)} mk): {desc}")

    # Tricky prime-number order + tight constraints
    inp228 = json.loads(open(os.path.join(DATASET_DIR, "228.json"), encoding="utf-8").read())
    inp_prime = copy.deepcopy(inp228)
    inp_prime["order"] = {"S": 73, "M": 119, "L": 51, "XL": 37}
    st_p = DatasetStats(inp_prime)
    plans_p = generate_candidate_plans(st_p, max_plies=25, max_sets=5, max_table_len=4500.0, n_candidates=5)
    assert len(plans_p) >= 3
    for ps in plans_p:
        assert _verify_decomp(st_p.order, ps.markers)
        assert all(sum(r.values()) <= 5 for r, _ in ps.markers)
    dt = (time.perf_counter() - t0) * 1000.0
    print(f"[PASS] Layer 1 on all 11 datasets + prime/constrained order in {dt:.1f} ms")


def test_constrained_e2e_with_feedback() -> None:
    inp = json.loads(open(os.path.join(DATASET_DIR, "228.json"), encoding="utf-8").read())
    # Tight limits: max_plies=50, max_sets=6, max_table_len=4200 mm (forces table-length feedback!)
    res = solve_cutting_plan(
        inp,
        mode="set_one_way",
        max_plies=50,
        max_sets=6,
        max_table_len=4200.0,
        executor=LocalExecutor(max_concurrent=2, threads_per_job=2),
        coarse_sec=1.8,
        polish_budget_sec=4.0,
        n_candidates=4,
    )
    assert res["valid"], "Constrained plan returned invalid"
    assert len(res["plans"]) >= 3, f"Expected >=3 valid plans, got {len(res['plans'])}"
    for pl in res["plans"]:
        val = validate_cutting_plan(
            inp, pl["output_json"],
            mode="set_one_way", max_plies=50, max_sets=6, max_table_len=4200.0,
            check_order=True,
        )
        assert val["valid"], f"Re-validation failed: {val['errors']}"
        assert pl["proposed_limits"]["max_plies_source"] == "user"
        assert pl["proposed_limits"]["max_sets_source"] == "user"
        assert pl["proposed_limits"]["max_table_len_source"] == "user"
    bp = res["best_plan"]
    print(
        f"[PASS] Constrained E2E (set_one_way, <=50 plies, <=6 sets, <=4.2m): "
        f"{len(res['plans'])} valid plans | best util={bp['kpis']['overall_util_pct']:.2f}% "
        f"spreads={bp['kpis']['independent_spreads']} maxL={bp['kpis']['max_marker_len_m']:.3f}m "
        f"in {res['elapsed_sec']:.1f}s"
    )


def test_http_worker_cluster_e2e() -> None:
    worker_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), "worker.py")
    proc = subprocess.Popen(
        [sys.executable, worker_py, "--host", "127.0.0.1", "--port", "18765", "--slots", "2", "--threads-per-slot", "2"],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    )
    try:
        time.sleep(0.5)
        inp = json.loads(open(os.path.join(DATASET_DIR, "dev3-105-pcs.json"), encoding="utf-8").read())
        ex = HttpClusterExecutor(
            ["http://127.0.0.1:18765", "http://127.0.0.1:19999"],  # second URL tests unhealthy fallback!
            local_fallback=LocalExecutor(max_concurrent=1, threads_per_job=2),
            include_local=False,
        )
        res = solve_cutting_plan(
            inp,
            mode="free_180",
            executor=ex,
            coarse_sec=1.5,
            polish_budget_sec=3.0,
            n_candidates=4,
        )
        assert res["valid"] and len(res["plans"]) >= 3
        bp = res["best_plan"]
        print(
            f"[PASS] HttpClusterExecutor + worker.py on dev3-105-pcs: "
            f"{len(res['plans'])} valid plans | best util={bp['kpis']['overall_util_pct']:.2f}% "
            f"markers={bp['kpis']['num_markers']} spreads={bp['kpis']['independent_spreads']} "
            f"auto_limits={bp['proposed_limits']} in {res['elapsed_sec']:.1f}s"
        )
    finally:
        proc.terminate()
        proc.wait(timeout=5)


if __name__ == "__main__":
    test_layer1_all_11_and_tricky_orders()
    test_constrained_e2e_with_feedback()
    test_http_worker_cluster_e2e()
    print("ALL PLANNER TESTS PASSED!")
