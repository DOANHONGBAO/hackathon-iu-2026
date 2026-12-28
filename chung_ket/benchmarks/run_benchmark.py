"""Automated Benchmark Runner, Competition Scorer & Regression Comparator.

Usage examples:
  # Fast iteration loop on 3 representative datasets + key Suite A/B/C cases
  python -m benchmarks.run_benchmark --mode quick

  # Full benchmark matrix across all datasets (Suites A + B + C)
  python -m benchmarks.run_benchmark --mode full --timeout 180 --workers 2

  # Cold-start timing (isolated empty cache) & comparison against previous run
  python -m benchmarks.run_benchmark --mode quick --no-cache --compare benchmarks/out/<prev>/results.json
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import signal
import subprocess
import sys
import tempfile
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

# Ensure repo root is on sys.path when invoked as script or module
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from benchmarks.scenarios import (
    DEFAULT_DATASET_DIR,
    BenchmarkScenario,
    DatasetProfile,
    discover_datasets,
    generate_official_3mode_matrix,
    generate_scenarios,
)
from benchmarks.validator import EPS, validate_solution

TIE_BREAKER_FABRIC_M = 0.01  # 1 cm (0.01 m) official tie-breaker threshold


def _resolve_solver_kind(requested: str) -> str:
    """Resolve `auto` to `backend` (backend/planner.py) or `main` (root planner.py)."""
    if requested in ("backend", "main"):
        return requested
    if (REPO_ROOT / "backend" / "planner.py").is_file():
        return "backend"
    if (REPO_ROOT / "planner.py").is_file():
        return "main"
    raise RuntimeError(
        "Không tìm thấy solver (`backend/planner.py` hoặc `planner.py` ở thư mục gốc)."
    )


def _run_solver_adapter(
    solver_kind: str,
    inp: dict[str, Any],
    *,
    omode: str,
    max_plies: int | None,
    max_sets: int | None,
    max_table: float | None,
    fast_time_sec: float,
    polish_time_sec: float,
    no_cache: bool,
) -> tuple[dict[str, Any], dict[str, Any], str | None, int, tempfile.TemporaryDirectory | None]:
    """Unified adapter returning `(official_output, proposed_limits_normalized, rec_plan_id, plans_count, tmp_ctx)`.

    Supports BOTH:
      - `backend`: `backend.planner.run_cut_order_plan` (MILP + `spade_strip`)
      - `main`: root `planner.solve_cutting_plan` (Two-Level Beam-DP + `finals-nest`)
    """
    tmp_cache_ctx = None

    if solver_kind == "backend":
        from backend import planner as planner_mod
        from backend import spade_engine as spade_mod

        if no_cache:
            tmp_cache_ctx = tempfile.TemporaryDirectory(prefix="spade_bench_nocache_")
            spade_mod.CACHE_DIR = Path(tmp_cache_ctx.name)
            spade_mod._MEM_CACHE.clear()

        plan_res = planner_mod.run_cut_order_plan(
            inp=inp,
            direction_mode=omode,
            max_plies_per_spread=max_plies,
            max_sets_per_marker=max_sets,
            max_table_length=max_table,
            fast_time_sec=fast_time_sec,
            polish_time_sec=polish_time_sec,
        )
        rec_id = plan_res.get("recommended_plan_id")
        plans = plan_res.get("plans") or []
        chosen_plan = next((p for p in plans if p.get("plan_id") == rec_id), None) or (
            plans[0] if plans else None
        )
        if chosen_plan is None or "official_output" not in chosen_plan:
            raise ValueError("Solver `backend` không trả về `plans` hoặc thiếu `official_output`.")
        proposed_raw = plan_res.get("proposed_limits") or {}
        return chosen_plan["official_output"], proposed_raw, rec_id, len(plans), tmp_cache_ctx

    if solver_kind == "main":
        import planner as main_planner  # type: ignore[import-not-found]

        mode_map = {
            "all_one_way": "all_one_way",
            "per_set_one_way": "set_one_way",
            "free_180": "free_180",
        }
        res = main_planner.solve_cutting_plan(
            inp,
            mode=mode_map[omode],
            max_plies=max_plies,
            max_sets=max_sets,
            max_table_len=max_table,
            coarse_sec=max(1.0, fast_time_sec * 3.0),
            polish_budget_sec=max(2.0, polish_time_sec * 4.0),
        )
        best = res.get("best_plan")
        plans = res.get("plans") or []
        if best is None or "output_json" not in best:
            raise ValueError("Solver `main` không trả về `best_plan` hoặc thiếu `output_json`.")
        plim = best.get("proposed_limits") or {}
        normalized_proposed = {
            "max_plies_per_spread": {
                "user_specified": plim.get("max_plies_source") == "user",
                "value": plim.get("max_plies"),
                "proposed_value": plim.get("max_plies"),
            },
            "max_sets_per_marker": {
                "user_specified": plim.get("max_sets_source") == "user",
                "value": plim.get("max_sets"),
                "proposed_value": plim.get("max_sets"),
            },
            "max_table_length": {
                "user_specified": plim.get("max_table_len_source") == "user",
                "value": plim.get("max_table_len_mm"),
                "proposed_value": plim.get("max_table_len_mm"),
            },
        }
        return (
            best["output_json"],
            normalized_proposed,
            str(best.get("strategy") or best.get("name") or "best"),
            len(plans),
            tmp_cache_ctx,
        )

    raise ValueError(f"Unsupported solver kind: {solver_kind}")


# ==============================================================================
# Single-Case Isolated Worker (called in child subprocess for hard timeout kill)
# ==============================================================================
def _execute_single_case(
    scenario_dict: dict[str, Any],
    *,
    solver_kind: str,
    fast_time_sec: float,
    polish_time_sec: float,
    no_cache: bool,
) -> dict[str, Any]:
    """Run solver + independent strict validator on ONE scenario inside an isolated process."""
    t_wall_start = time.perf_counter()

    tmp_cache_ctx = None
    try:
        inp = json.loads(Path(scenario_dict["dataset_path"]).read_text(encoding="utf-8"))

        max_plies = scenario_dict["max_plies"]
        max_sets = scenario_dict["max_sets_per_marker"]
        max_table = scenario_dict["max_table_length"]
        omode = scenario_dict["orientation_mode"]

        raw_out, proposed_raw, rec_id, plans_count, tmp_cache_ctx = _run_solver_adapter(
            solver_kind,
            inp,
            omode=omode,
            max_plies=max_plies,
            max_sets=max_sets,
            max_table=max_table,
            fast_time_sec=fast_time_sec,
            polish_time_sec=polish_time_sec,
            no_cache=no_cache,
        )
        elapsed_sec = time.perf_counter() - t_wall_start

        # Verify strict JSON round-trip serialization matching Official Exam PDF format
        official_out = json.loads(json.dumps(raw_out, allow_nan=False))

        p_plies_meta = proposed_raw.get("max_plies_per_spread") or {}
        p_sets_meta = proposed_raw.get("max_sets_per_marker") or {}
        p_table_meta = proposed_raw.get("max_table_length") or {}

        proposed_max_plies = p_plies_meta.get("proposed_value", p_plies_meta.get("value"))
        proposed_max_sets = p_sets_meta.get("proposed_value", p_sets_meta.get("value"))
        proposed_table_length = p_table_meta.get("proposed_value", p_table_meta.get("value"))

        # Run 100% INDEPENDENT Strict Validator (benchmarks/validator.py)
        vrep = validate_solution(
            inp=inp,
            out=official_out,
            orientation_mode=omode,
            max_plies=max_plies,
            max_sets_per_marker=max_sets,
            max_table_length=max_table,
            runtime_seconds=elapsed_sec,
            eps=EPS,
        )

        # Verify Default vs Override & Proposed-Limits contract strictly
        contract_errors: list[str] = []
        actual_max_spread = max(
            (sp for md in vrep.marker_details for sp in md.get("spreads", [])),
            default=0,
        )
        actual_max_sets = max(
            (int(md.get("total_sets", 0)) for md in vrep.marker_details),
            default=0,
        )
        actual_max_len_mm = float(vrep.metrics.get("max_marker_length_mm", 0.0))

        # Check `max_plies` contract
        if max_plies is None:
            if proposed_max_plies is None or int(proposed_max_plies) <= 0:
                contract_errors.append(
                    "Thiếu `proposed_max_plies` hợp lệ khi `max_plies=None`."
                )
            elif actual_max_spread > int(proposed_max_plies):
                contract_errors.append(
                    f"Thực tế max_spread={actual_max_spread} > proposed_max_plies={proposed_max_plies}."
                )
            if p_plies_meta.get("user_specified") is True:
                contract_errors.append("`max_plies=None` nhưng solver đánh dấu `user_specified=True`.")
        else:
            if p_plies_meta.get("user_specified") is not True:
                contract_errors.append(
                    f"`max_plies={max_plies}` nhưng solver không đánh dấu `user_specified=True`."
                )

        # Check `max_sets_per_marker` contract
        if max_sets is None:
            if proposed_max_sets is None or int(proposed_max_sets) <= 0:
                contract_errors.append(
                    "Thiếu `proposed_max_sets` hợp lệ khi `max_sets_per_marker=None`."
                )
            elif actual_max_sets > int(proposed_max_sets):
                contract_errors.append(
                    f"Thực tế max_sets={actual_max_sets} > proposed_max_sets={proposed_max_sets}."
                )
            if p_sets_meta.get("user_specified") is True:
                contract_errors.append(
                    "`max_sets_per_marker=None` nhưng solver đánh dấu `user_specified=True`."
                )
        else:
            if p_sets_meta.get("user_specified") is not True:
                contract_errors.append(
                    f"`max_sets_per_marker={max_sets}` nhưng solver không đánh dấu `user_specified=True`."
                )

        # Check `max_table_length` contract
        if max_table is None:
            if proposed_table_length is None or float(proposed_table_length) <= 0:
                contract_errors.append(
                    "Thiếu `proposed_table_length` hợp lệ khi `max_table_length=None`."
                )
            elif actual_max_len_mm > float(proposed_table_length) + EPS:
                contract_errors.append(
                    f"Thực tế max_marker_length={actual_max_len_mm:.2f} mm > proposed_table_length={proposed_table_length} mm."
                )
            if p_table_meta.get("user_specified") is True:
                contract_errors.append(
                    "`max_table_length=None` nhưng solver đánh dấu `user_specified=True`."
                )
        else:
            if p_table_meta.get("user_specified") is not True:
                contract_errors.append(
                    f"`max_table_length={max_table}` nhưng solver không đánh dấu `user_specified=True`."
                )

        all_errors = list(vrep.errors) + contract_errors
        final_status = "PASS" if len(all_errors) == 0 else "FAIL"

        return {
            **scenario_dict,
            "status": final_status,
            "error_count": len(all_errors),
            "errors": all_errors,
            "recommended_plan_id": rec_id,
            "plans_generated": plans_count,
            "proposed_max_plies": int(proposed_max_plies) if proposed_max_plies is not None else None,
            "proposed_max_sets": int(proposed_max_sets) if proposed_max_sets is not None else None,
            "proposed_table_length": round(float(proposed_table_length), 2)
            if proposed_table_length is not None
            else None,
            "actual_max_spread": actual_max_spread,
            "actual_max_sets": actual_max_sets,
            "max_vertex_error_mm": round(vrep.max_vertex_error_mm, 6),
            "overlap_violation_count": len(vrep.overlap_violations),
            "metrics": vrep.metrics,
            "marker_details": vrep.marker_details,
            "order_check": vrep.order_check,
        }
    except Exception as exc:
        elapsed_sec = time.perf_counter() - t_wall_start
        return _make_error_record(
            scenario_dict,
            status="ERROR",
            runtime_sec=elapsed_sec,
            errors=[f"{type(exc).__name__}: {exc}"],
        )
    finally:
        if tmp_cache_ctx is not None:
            tmp_cache_ctx.cleanup()


def _make_error_record(
    scenario_dict: dict[str, Any],
    *,
    status: str,
    runtime_sec: float,
    errors: list[str],
) -> dict[str, Any]:
    return {
        **scenario_dict,
        "status": status,
        "error_count": len(errors),
        "errors": errors,
        "recommended_plan_id": None,
        "plans_generated": 0,
        "proposed_max_plies": None,
        "proposed_max_sets": None,
        "proposed_table_length": None,
        "actual_max_spread": None,
        "actual_max_sets": None,
        "max_vertex_error_mm": None,
        "overlap_violation_count": 0,
        "metrics": {
            "num_markers": 0,
            "num_spreads": 0,
            "marker_lengths_m": [],
            "marker_efficiencies_pct": [],
            "max_marker_length_mm": 0.0,
            "max_marker_length_m": 0.0,
            "overall_efficiency_pct": 0.0,
            "total_fabric_m": 0.0,
            "avg_norm_m_per_unit": 0.0,
            "per_size_norm_m_per_unit": {},
            "waste_fabric_m": 0.0,
            "runtime_seconds": round(runtime_sec, 4),
            "runtime_minutes": round(runtime_sec / 60.0, 5),
            "W_mm": 0.0,
            "total_order": 0,
            "total_piece_area_all_plies_mm2": 0.0,
            "total_fabric_area_all_plies_mm2": 0.0,
        },
        "marker_details": [],
        "order_check": {},
    }


def _kill_process_tree(proc: subprocess.Popen[str]) -> None:
    try:
        if os.name == "posix":
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
        else:
            proc.kill()
    except Exception:
        try:
            proc.kill()
        except Exception:
            pass


# ==============================================================================
# Parallel Subprocess Pool with Strict Per-Case Timeout
# ==============================================================================
def run_all_scenarios(
    scenarios: list[BenchmarkScenario],
    *,
    solver_kind: str,
    timeout_sec: float,
    workers: int,
    fast_time_sec: float,
    polish_time_sec: float,
    no_cache: bool,
) -> list[dict[str, Any]]:
    """Execute scenarios in isolated child processes with `--workers` concurrency and hard `--timeout`."""
    total = len(scenarios)
    results_by_idx: dict[int, dict[str, Any]] = {}
    pending_idx = 0
    active: list[dict[str, Any]] = []

    with tempfile.TemporaryDirectory(prefix="spade_bench_ipc_") as ipc_dir:
        ipc_root = Path(ipc_dir)

        while pending_idx < total or active:
            # Launch new child processes up to `workers`
            while pending_idx < total and len(active) < max(1, workers):
                sc = scenarios[pending_idx]
                in_path = ipc_root / f"case_{pending_idx:04d}_in.json"
                out_path = ipc_root / f"case_{pending_idx:04d}_out.json"
                in_path.write_text(json.dumps(sc.to_dict()), encoding="utf-8")

                cmd = [
                    sys.executable,
                    "-m",
                    "benchmarks.run_benchmark",
                    "--_single-case-in",
                    str(in_path),
                    "--_single-case-out",
                    str(out_path),
                    "--solver",
                    solver_kind,
                    "--fast-time",
                    str(fast_time_sec),
                    "--polish-time",
                    str(polish_time_sec),
                ]
                if no_cache:
                    cmd.append("--no-cache")

                proc = subprocess.Popen(
                    cmd,
                    cwd=str(REPO_ROOT),
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    text=True,
                    start_new_session=(os.name == "posix"),
                )
                active.append(
                    {
                        "idx": pending_idx,
                        "scenario": sc,
                        "proc": proc,
                        "out_path": out_path,
                        "started_at": time.monotonic(),
                    }
                )
                pending_idx += 1

            # Poll active workers for completion or hard timeout
            next_active: list[dict[str, Any]] = []
            now = time.monotonic()
            for item in active:
                proc: subprocess.Popen[str] = item["proc"]
                sc: BenchmarkScenario = item["scenario"]
                elapsed = now - item["started_at"]
                rc = proc.poll()

                if rc is None and elapsed > timeout_sec:
                    _kill_process_tree(proc)
                    try:
                        proc.communicate(timeout=2)
                    except Exception:
                        pass
                    rec = _make_error_record(
                        sc.to_dict(),
                        status="TIMEOUT",
                        runtime_sec=elapsed,
                        errors=[f"Vượt quá giới hạn thời gian --timeout={timeout_sec:g}s."],
                    )
                    results_by_idx[item["idx"]] = rec
                    _print_progress(len(results_by_idx), total, rec)
                    continue

                if rc is None:
                    next_active.append(item)
                    continue

                stdout_txt, stderr_txt = proc.communicate()
                out_path: Path = item["out_path"]
                if out_path.is_file():
                    try:
                        rec = json.loads(out_path.read_text(encoding="utf-8"))
                    except Exception as exc:
                        rec = _make_error_record(
                            sc.to_dict(),
                            status="ERROR",
                            runtime_sec=elapsed,
                            errors=[f"Không đọc được kết quả IPC: {exc}"],
                        )
                else:
                    err_tail = (stderr_txt or stdout_txt or f"exit_code={rc}").strip()[-400:]
                    rec = _make_error_record(
                        sc.to_dict(),
                        status="ERROR",
                        runtime_sec=elapsed,
                        errors=[f"Tiến trình con thoát lỗi (rc={rc}): {err_tail}"],
                    )
                results_by_idx[item["idx"]] = rec
                _print_progress(len(results_by_idx), total, rec)

            active = next_active
            if active:
                time.sleep(0.05)

    return [results_by_idx[i] for i in range(total)]


def _print_progress(done: int, total: int, rec: dict[str, Any]) -> None:
    m = rec["metrics"]
    status = rec["status"]
    eff = m.get("overall_efficiency_pct", 0.0)
    fab = m.get("total_fabric_m", 0.0)
    sec = m.get("runtime_seconds", 0.0)
    mk = m.get("num_markers", 0)
    sp = m.get("num_spreads", 0)
    tag = (
        f"[{done:3d}/{total:3d}] {status:7s} | {rec['case_id']:44s} | "
        f"eff={eff:6.2f}% | fab={fab:8.2f}m | {mk:2d}M/{sp:3d}S | {sec:6.2f}s"
    )
    if status != "PASS" and rec.get("errors"):
        tag += f" | ERR: {rec['errors'][0][:90]}"
    print(tag, flush=True)


# ==============================================================================
# Competition Score Aggregation & Regression Comparison
# ==============================================================================
def compute_competition_scores(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Aggregate official Competition Scores per `(suite, config_tag, orientation_mode)`."""
    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in records:
        grouped[(r["suite"], r["config_tag"], r["orientation_mode"])].append(r)

    summary: list[dict[str, Any]] = []
    for (suite, config_tag, omode), items in sorted(grouped.items()):
        pass_items = [r for r in items if r["status"] == "PASS"]
        fail_cnt = sum(1 for r in items if r["status"] == "FAIL")
        timeout_cnt = sum(1 for r in items if r["status"] == "TIMEOUT")
        error_cnt = sum(1 for r in items if r["status"] == "ERROR")

        sum_piece_area = sum(
            float(r["metrics"].get("total_piece_area_all_plies_mm2", 0.0)) for r in pass_items
        )
        sum_fabric_area = sum(
            float(r["metrics"].get("total_fabric_area_all_plies_mm2", 0.0)) for r in pass_items
        )
        comp_eff = (sum_piece_area / sum_fabric_area * 100.0) if sum_fabric_area > 0 else 0.0
        total_fab_m = sum(float(r["metrics"].get("total_fabric_m", 0.0)) for r in pass_items)
        total_rt_sec = sum(float(r["metrics"].get("runtime_seconds", 0.0)) for r in items)
        avg_markers = (
            sum(int(r["metrics"].get("num_markers", 0)) for r in pass_items) / len(pass_items)
            if pass_items
            else 0.0
        )
        avg_spreads = (
            sum(int(r["metrics"].get("num_spreads", 0)) for r in pass_items) / len(pass_items)
            if pass_items
            else 0.0
        )

        summary.append(
            {
                "suite": suite,
                "config_tag": config_tag,
                "orientation_mode": omode,
                "total_cases": len(items),
                "pass_count": len(pass_items),
                "fail_count": fail_cnt,
                "timeout_count": timeout_cnt,
                "error_count": error_cnt,
                "competition_efficiency_pct": round(comp_eff, 4),
                "total_fabric_m": round(total_fab_m, 4),
                "total_runtime_seconds": round(total_rt_sec, 4),
                "total_runtime_minutes": round(total_rt_sec / 60.0, 5),
                "avg_markers": round(avg_markers, 2),
                "avg_spreads": round(avg_spreads, 2),
            }
        )
    return summary


def compare_with_baseline(
    new_records: list[dict[str, Any]],
    new_scores: list[dict[str, Any]],
    old_results_path: Path,
) -> dict[str, Any]:
    """Compare current benchmark run against an older `results.json`."""
    old_data = json.loads(old_results_path.read_text(encoding="utf-8"))
    old_by_case = {r["case_id"]: r for r in old_data.get("cases", [])}
    old_by_cfg = {
        (s["suite"], s["config_tag"], s["orientation_mode"]): s
        for s in old_data.get("competition_scores", [])
    }

    case_deltas: list[dict[str, Any]] = []
    status_regressions: list[str] = []
    status_fixes: list[str] = []

    for r in new_records:
        cid = r["case_id"]
        old = old_by_case.get(cid)
        if not old:
            continue
        new_m = r["metrics"]
        old_m = old["metrics"]
        d_eff = float(new_m.get("overall_efficiency_pct", 0.0)) - float(
            old_m.get("overall_efficiency_pct", 0.0)
        )
        d_fab = float(new_m.get("total_fabric_m", 0.0)) - float(old_m.get("total_fabric_m", 0.0))
        d_rt = float(new_m.get("runtime_seconds", 0.0)) - float(old_m.get("runtime_seconds", 0.0))

        # Competition ranking verdict with <= 1 cm (0.01 m) tie-breaker by runtime
        if r["status"] != old["status"]:
            if old["status"] == "PASS" and r["status"] != "PASS":
                status_regressions.append(f"{cid}: PASS -> {r['status']}")
                verdict = "REGRESSION_FAIL"
            elif old["status"] != "PASS" and r["status"] == "PASS":
                status_fixes.append(f"{cid}: {old['status']} -> PASS")
                verdict = "FIXED_PASS"
            else:
                verdict = f"{old['status']}->{r['status']}"
        elif abs(d_fab) <= TIE_BREAKER_FABRIC_M:
            if d_rt < -0.005:
                verdict = "TIE_FABRIC_FASTER"
            elif d_rt > 0.005:
                verdict = "TIE_FABRIC_SLOWER"
            else:
                verdict = "SAME"
        elif d_fab < 0:
            verdict = "BETTER_FABRIC"
        else:
            verdict = "WORSE_FABRIC"

        case_deltas.append(
            {
                "case_id": cid,
                "dataset_name": r["dataset_name"],
                "config_tag": r["config_tag"],
                "old_status": old["status"],
                "new_status": r["status"],
                "old_eff_pct": round(float(old_m.get("overall_efficiency_pct", 0.0)), 4),
                "new_eff_pct": round(float(new_m.get("overall_efficiency_pct", 0.0)), 4),
                "delta_eff_pct": round(d_eff, 4),
                "old_fabric_m": round(float(old_m.get("total_fabric_m", 0.0)), 4),
                "new_fabric_m": round(float(new_m.get("total_fabric_m", 0.0)), 4),
                "delta_fabric_m": round(d_fab, 4),
                "old_runtime_sec": round(float(old_m.get("runtime_seconds", 0.0)), 4),
                "new_runtime_sec": round(float(new_m.get("runtime_seconds", 0.0)), 4),
                "delta_runtime_sec": round(d_rt, 4),
                "verdict": verdict,
            }
        )

    # Compute apples-to-apples config-level deltas strictly over matched case_ids
    matched_ids = {c["case_id"] for c in case_deltas}
    matched_new_scores = compute_competition_scores(
        [r for r in new_records if r["case_id"] in matched_ids]
    )
    matched_old_scores = compute_competition_scores(
        [r for r in old_data.get("cases", []) if r["case_id"] in matched_ids]
    )
    old_by_cfg = {
        (s["suite"], s["config_tag"], s["orientation_mode"]): s for s in matched_old_scores
    }

    config_deltas: list[dict[str, Any]] = []
    for s in matched_new_scores:
        key = (s["suite"], s["config_tag"], s["orientation_mode"])
        old_s = old_by_cfg.get(key)
        if not old_s:
            continue
        d_eff = s["competition_efficiency_pct"] - old_s["competition_efficiency_pct"]
        d_fab = s["total_fabric_m"] - old_s["total_fabric_m"]
        d_rt = s["total_runtime_seconds"] - old_s["total_runtime_seconds"]
        tie_flag = abs(d_fab) <= TIE_BREAKER_FABRIC_M
        config_deltas.append(
            {
                "suite": s["suite"],
                "config_tag": s["config_tag"],
                "orientation_mode": s["orientation_mode"],
                "matched_datasets": s["total_cases"],
                "old_eff_pct": old_s["competition_efficiency_pct"],
                "new_eff_pct": s["competition_efficiency_pct"],
                "delta_eff_pct": round(d_eff, 4),
                "delta_fabric_m": round(d_fab, 4),
                "delta_runtime_sec": round(d_rt, 4),
                "fabric_tie_1cm": tie_flag,
                "winner": (
                    ("NEW (faster tie-break)" if d_rt < 0 else "OLD (faster tie-break)")
                    if tie_flag and abs(d_rt) > 1e-4
                    else ("TIE" if tie_flag else ("NEW" if d_fab < 0 else "OLD"))
                ),
            }
        )

    return {
        "baseline_file": str(old_results_path),
        "matched_cases": len(case_deltas),
        "status_regressions": status_regressions,
        "status_fixes": status_fixes,
        "avg_delta_eff_pct": round(
            sum(c["delta_eff_pct"] for c in case_deltas) / len(case_deltas), 4
        )
        if case_deltas
        else 0.0,
        "total_delta_fabric_m": round(sum(c["delta_fabric_m"] for c in case_deltas), 4),
        "total_delta_runtime_sec": round(sum(c["delta_runtime_sec"] for c in case_deltas), 4),
        "config_deltas": config_deltas,
        "case_deltas": case_deltas,
    }


# ==============================================================================
# Export Writers: results.json, results.csv, report.md
# ==============================================================================
def write_csv_report(records: list[dict[str, Any]], csv_path: Path) -> None:
    fieldnames = [
        "case_id",
        "suite",
        "sub_suite",
        "config_tag",
        "dataset_name",
        "orientation_mode",
        "in_max_plies",
        "in_max_sets_per_marker",
        "in_max_table_length_mm",
        "proposed_max_plies",
        "proposed_max_sets",
        "proposed_table_length_mm",
        "status",
        "error_count",
        "num_markers",
        "num_spreads",
        "max_marker_length_m",
        "marker_lengths_m",
        "marker_efficiencies_pct",
        "overall_efficiency_pct",
        "total_fabric_m",
        "avg_norm_m_per_unit",
        "per_size_norm_m_per_unit",
        "waste_fabric_m",
        "runtime_seconds",
        "runtime_minutes",
        "max_vertex_error_mm",
        "overlap_violation_count",
        "errors",
    ]
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames)
        writer.writeheader()
        for r in records:
            m = r["metrics"]
            writer.writerow(
                {
                    "case_id": r["case_id"],
                    "suite": r["suite"],
                    "sub_suite": r["sub_suite"],
                    "config_tag": r["config_tag"],
                    "dataset_name": r["dataset_name"],
                    "orientation_mode": r["orientation_mode"],
                    "in_max_plies": r["max_plies"] if r["max_plies"] is not None else "None",
                    "in_max_sets_per_marker": r["max_sets_per_marker"]
                    if r["max_sets_per_marker"] is not None
                    else "None",
                    "in_max_table_length_mm": r["max_table_length"]
                    if r["max_table_length"] is not None
                    else "None",
                    "proposed_max_plies": r["proposed_max_plies"],
                    "proposed_max_sets": r["proposed_max_sets"],
                    "proposed_table_length_mm": r["proposed_table_length"],
                    "status": r["status"],
                    "error_count": r["error_count"],
                    "num_markers": m.get("num_markers", 0),
                    "num_spreads": m.get("num_spreads", 0),
                    "max_marker_length_m": m.get("max_marker_length_m", 0.0),
                    "marker_lengths_m": ";".join(
                        f"{x:.3f}" for x in m.get("marker_lengths_m", [])
                    ),
                    "marker_efficiencies_pct": ";".join(
                        f"{x:.2f}" for x in m.get("marker_efficiencies_pct", [])
                    ),
                    "overall_efficiency_pct": m.get("overall_efficiency_pct", 0.0),
                    "total_fabric_m": m.get("total_fabric_m", 0.0),
                    "avg_norm_m_per_unit": m.get("avg_norm_m_per_unit", 0.0),
                    "per_size_norm_m_per_unit": json.dumps(
                        m.get("per_size_norm_m_per_unit", {}), ensure_ascii=False
                    ),
                    "waste_fabric_m": m.get("waste_fabric_m", 0.0),
                    "runtime_seconds": m.get("runtime_seconds", 0.0),
                    "runtime_minutes": m.get("runtime_minutes", 0.0),
                    "max_vertex_error_mm": r.get("max_vertex_error_mm"),
                    "overlap_violation_count": r.get("overlap_violation_count", 0),
                    "errors": " | ".join(r.get("errors", [])),
                }
            )


def _fmt_opt(val: Any) -> str:
    return "None" if val is None else str(val)


def write_markdown_report(
    *,
    meta: dict[str, Any],
    profiles: list[DatasetProfile],
    records: list[dict[str, Any]],
    scores: list[dict[str, Any]],
    comparison: dict[str, Any] | None,
    md_path: Path,
) -> None:
    total = len(records)
    n_pass = sum(1 for r in records if r["status"] == "PASS")
    n_fail = sum(1 for r in records if r["status"] == "FAIL")
    n_to = sum(1 for r in records if r["status"] == "TIMEOUT")
    n_err = sum(1 for r in records if r["status"] == "ERROR")
    pass_rate = (n_pass / total * 100.0) if total > 0 else 0.0

    lines: list[str] = []
    lines.append("# SPaDe Automated Benchmark & Strict Validation Report")
    lines.append("")
    lines.append(f"- **Timestamp:** `{meta['timestamp']}`")
    lines.append(
        f"- **Mode:** `{meta['mode']}` | **Suites:** `{','.join(meta['suites'])}` | "
        f"**Datasets:** `{len(profiles)}` | **Workers:** `{meta['workers']}` | "
        f"**Timeout:** `{meta['timeout_sec']}s` | **Cache:** `{'OFF (cold)' if meta['no_cache'] else 'ON (shared)'}`"
    )
    lines.append(
        f"- **Overall Result:** **{n_pass}/{total} PASS ({pass_rate:.1f}%)** "
        f"(FAIL: `{n_fail}`, TIMEOUT: `{n_to}`, ERROR: `{n_err}`) | "
        f"**Total Wall Time:** `{meta['wall_seconds']:.2f}s` (`{meta['wall_seconds']/60.0:.2f} min`)"
    )
    lines.append("")

    # 1. Competition Score Summary Table
    lines.append("## 1. Competition Score theo từng cấu hình")
    lines.append(
        "> Công thức: `Hiệu suất chung = Tổng diện tích chi tiết mọi lớp / (Tổng vải × W) × 100`. "
        "Tie-breaker: chênh lệch tổng vải `<= 0.01 m` (1 cm) phân thắng bại bằng thời gian chạy."
    )
    lines.append("")
    lines.append(
        "| Suite | Config Tag | Orientation | PASS / Total | Comp. Eff (%) | Total Fabric (m) | Total Time (min) | Avg Markers | Avg Spreads |"
    )
    lines.append("|---|---|---|---:|---:|---:|---:|---:|---:|")
    for s in scores:
        lines.append(
            f"| `{s['suite']}` | `{s['config_tag']}` | `{s['orientation_mode']}` | "
            f"{s['pass_count']}/{s['total_cases']} | **{s['competition_efficiency_pct']:.2f}%** | "
            f"{s['total_fabric_m']:.2f} | {s['total_runtime_minutes']:.3f} | "
            f"{s['avg_markers']:.1f} | {s['avg_spreads']:.1f} |"
        )
    lines.append("")

    # 2. Suite A — Baseline Auto-Optimize Trade-off (3 Orientation Modes)
    suite_a = [r for r in records if r["suite"] == "A_baseline"]
    if suite_a:
        lines.append("## 2. Suite A — Baseline Auto-Optimize (3 Chế độ hướng)")
        lines.append("")
        lines.append(
            "| Dataset | Orientation | Status | Eff (%) | Total Fabric (m) | Avg Norm (m/SP) | Waste (m) | Markers / Spreads | Proposed (Plies / Sets / Table mm) | Time (s) |"
        )
        lines.append("|---|---|---|---:|---:|---:|---:|---:|---|---:|")
        for r in suite_a:
            m = r["metrics"]
            prop = f"{r['proposed_max_plies']} / {r['proposed_max_sets']} / {r['proposed_table_length']}"
            lines.append(
                f"| `{r['dataset_name']}` | `{r['orientation_mode']}` | **{r['status']}** | "
                f"{m['overall_efficiency_pct']:.2f}% | {m['total_fabric_m']:.2f} | "
                f"{m['avg_norm_m_per_unit']:.4f} | {m['waste_fabric_m']:.2f} | "
                f"{m['num_markers']} / {m['num_spreads']} | `{prop}` | {m['runtime_seconds']:.2f} |"
            )
        lines.append("")

    # 3. Suite B — Partial Override Matrix (2^3 = 8 combinations)
    suite_b = [r for r in records if r["suite"] == "B_override"]
    if suite_b:
        lines.append("## 3. Suite B — Partial Override Matrix (Đủ 2³ = 8 tổ hợp None / User-set)")
        lines.append("")
        lines.append(
            "| Dataset | Config | Input (Plies / Sets / Table) | Proposed (Plies / Sets / Table) | Actual Max (Spread / Sets / Len mm) | Status | Eff (%) | Time (s) |"
        )
        lines.append("|---|---|---|---|---|---|---:|---:|")
        for r in suite_b:
            m = r["metrics"]
            in_s = f"{_fmt_opt(r['max_plies'])} / {_fmt_opt(r['max_sets_per_marker'])} / {_fmt_opt(r['max_table_length'])}"
            pr_s = f"{r['proposed_max_plies']} / {r['proposed_max_sets']} / {r['proposed_table_length']}"
            ac_s = f"{r['actual_max_spread']} / {r['actual_max_sets']} / {m['max_marker_length_mm']:.1f}"
            lines.append(
                f"| `{r['dataset_name']}` | `{r['config_tag']}` | `{in_s}` | `{pr_s}` | `{ac_s}` | "
                f"**{r['status']}** | {m['overall_efficiency_pct']:.2f}% | {m['runtime_seconds']:.2f} |"
            )
        lines.append("")

    # 4. Suite C — Stress & Sensitivity Sweep (or Official User-Hyperparameter Matrix)
    suite_u = [r for r in records if r["suite"] == "U_user_hparams"]
    if suite_u:
        lines.append("## 4. Bảng chi tiết các cấu hình Hyperparameters Người dùng × 3 Mode xoay")
        lines.append("")
        lines.append(
            "| Config | Dataset | Orientation | Input (Plies/Sets/Table) | Proposed (Plies/Sets/Table) | Status | Eff (%) | Fabric (m) | M / S | Time (s) |"
        )
        lines.append("|---|---|---|---|---|---|---:|---:|---:|---:|")
        for r in suite_u:
            m = r["metrics"]
            in_s = f"{_fmt_opt(r['max_plies'])} / {_fmt_opt(r['max_sets_per_marker'])} / {_fmt_opt(r['max_table_length'])}"
            pr_s = f"{r['proposed_max_plies']} / {r['proposed_max_sets']} / {r['proposed_table_length']}"
            lines.append(
                f"| `{r['config_tag']}` | `{r['dataset_name']}` | `{r['orientation_mode']}` | "
                f"`{in_s}` | `{pr_s}` | **{r['status']}** | {m['overall_efficiency_pct']:.2f}% | "
                f"{m['total_fabric_m']:.2f} | {m['num_markers']}/{m['num_spreads']} | {m['runtime_seconds']:.2f} |"
            )
        lines.append("")

    suite_c = [r for r in records if r["suite"] == "C_stress"]
    if suite_c:
        lines.append("## 4. Suite C — Stress & Sensitivity Sweep")
        lines.append("")
        lines.append(
            "| Sub-Suite | Dataset | Config | Input (Plies / Sets / Table) | Mode | Status | Eff (%) | Fabric (m) | Max Len (m) | M / S | Time (s) |"
        )
        lines.append("|---|---|---|---|---|---|---:|---:|---:|---:|---:|")
        for r in suite_c:
            m = r["metrics"]
            in_s = f"{_fmt_opt(r['max_plies'])} / {_fmt_opt(r['max_sets_per_marker'])} / {_fmt_opt(r['max_table_length'])}"
            lines.append(
                f"| `{r['sub_suite']}` | `{r['dataset_name']}` | `{r['config_tag']}` | `{in_s}` | "
                f"`{r['orientation_mode']}` | **{r['status']}** | {m['overall_efficiency_pct']:.2f}% | "
                f"{m['total_fabric_m']:.2f} | {m['max_marker_length_m']:.3f} | "
                f"{m['num_markers']}/{m['num_spreads']} | {m['runtime_seconds']:.2f} |"
            )
        lines.append("")

    # 5. Top Lowest-Efficiency Cases & Top Slowest Cases
    pass_records = [r for r in records if r["status"] == "PASS"]
    if pass_records:
        lines.append("## 5. Top 5 Case Hiệu suất Thấp nhất (PASS)")
        lines.append("")
        lines.append("| Case ID | Dataset | Config | Eff (%) | Total Fabric (m) | Max Len (m) | Time (s) |")
        lines.append("|---|---|---|---:|---:|---:|---:|")
        for r in sorted(pass_records, key=lambda x: x["metrics"]["overall_efficiency_pct"])[:5]:
            m = r["metrics"]
            lines.append(
                f"| `{r['case_id']}` | `{r['dataset_name']}` | `{r['config_tag']}` | "
                f"{m['overall_efficiency_pct']:.2f}% | {m['total_fabric_m']:.2f} | "
                f"{m['max_marker_length_m']:.3f} | {m['runtime_seconds']:.2f} |"
            )
        lines.append("")

    lines.append("## 6. Top 5 Case Chạy Chậm nhất")
    lines.append("")
    lines.append("| Case ID | Dataset | Config | Status | Time (s) | Eff (%) | Markers / Spreads |")
    lines.append("|---|---|---|---|---:|---:|---:|")
    for r in sorted(records, key=lambda x: -x["metrics"]["runtime_seconds"])[:5]:
        m = r["metrics"]
        lines.append(
            f"| `{r['case_id']}` | `{r['dataset_name']}` | `{r['config_tag']}` | **{r['status']}** | "
            f"{m['runtime_seconds']:.2f} | {m['overall_efficiency_pct']:.2f}% | "
            f"{m['num_markers']} / {m['num_spreads']} |"
        )
    lines.append("")

    # 7. Detailed Violations (if any)
    bad_records = [r for r in records if r["status"] != "PASS"]
    lines.append("## 7. Danh sách Lỗi / Vi phạm")
    lines.append("")
    if not bad_records:
        lines.append("**Không có lỗi vi phạm nào — 100% PASS qua Strict Validator (`EPS = 0.01 mm`)!**")
    else:
        for r in bad_records:
            lines.append(f"### `{r['case_id']}` — **{r['status']}** ({r['error_count']} lỗi)")
            for err in r.get("errors", [])[:15]:
                lines.append(f"- {err}")
    lines.append("")

    # 8. Comparison vs Baseline (`--compare`)
    if comparison is not None:
        lines.append("## 8. So sánh với Phiên bản trước (`--compare`)")
        lines.append("")
        lines.append(f"- **Baseline:** `{comparison['baseline_file']}`")
        lines.append(
            f"- **Matched cases:** `{comparison['matched_cases']}` | "
            f"**Avg Δ Eff:** `{comparison['avg_delta_eff_pct']:+.4f}%` | "
            f"**Total Δ Fabric:** `{comparison['total_delta_fabric_m']:+.4f} m` | "
            f"**Total Δ Time:** `{comparison['total_delta_runtime_sec']:+.2f}s`"
        )
        if comparison["status_regressions"]:
            lines.append(f"- **REGRESSIONS (PASS→FAIL):** `{len(comparison['status_regressions'])}`")
            for s in comparison["status_regressions"]:
                lines.append(f"  - {s}")
        if comparison["status_fixes"]:
            lines.append(f"- **FIXES (FAIL→PASS):** `{len(comparison['status_fixes'])}`")
            for s in comparison["status_fixes"]:
                lines.append(f"  - {s}")
        lines.append("")
        lines.append(
            "| Config Tag | Orientation | Old Eff (%) | New Eff (%) | Δ Eff (%) | Δ Fabric (m) | Δ Time (s) | Verdict (Tie ≤ 1cm) |"
        )
        lines.append("|---|---|---:|---:|---:|---:|---:|---|")
        for cd in comparison["config_deltas"]:
            lines.append(
                f"| `{cd['config_tag']}` | `{cd['orientation_mode']}` | "
                f"{cd['old_eff_pct']:.2f}% | {cd['new_eff_pct']:.2f}% | "
                f"{cd['delta_eff_pct']:+.3f}% | {cd['delta_fabric_m']:+.4f} | "
                f"{cd['delta_runtime_sec']:+.2f} | **{cd['winner']}** |"
            )
        lines.append("")

    md_path.write_text("\n".join(lines), encoding="utf-8")


# ==============================================================================
# CLI Entrypoint
# ==============================================================================
def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Automated Benchmark & Independent Strict Validator (IT Hackathon 2026 Final Round)."
    )
    p.add_argument(
        "--solver",
        choices=("auto", "backend", "main"),
        default="auto",
        help="Solver adapter: `backend` (backend/planner.py MILP+spade_strip), `main` (root planner.py Beam-DP+finals-nest), or `auto`.",
    )
    p.add_argument(
        "--mode",
        choices=("quick", "full", "official"),
        default="quick",
        help="quick: 3 representative datasets; full: all datasets x Suites A/B/C; official: 10 official datasets x 6 tight profiles (Auto + 5 User-Hyperparam configs) x 3 orientation modes.",
    )
    p.add_argument(
        "--suites",
        default="A,B,C",
        help="Comma-separated suites to run (default: A,B,C).",
    )
    p.add_argument(
        "--datasets",
        default="",
        help="Optional comma-separated dataset filenames/stems (e.g. 228,9968).",
    )
    p.add_argument(
        "--dataset-dir",
        type=Path,
        default=DEFAULT_DATASET_DIR,
        help="Directory containing Final Round JSON datasets.",
    )
    p.add_argument(
        "--exclude-dev",
        action="store_true",
        help="Exclude dev*.json files (run strictly on the 10 production multi-size datasets).",
    )
    p.add_argument(
        "--timeout",
        type=float,
        default=180.0,
        help="Hard wall-clock timeout in seconds per benchmark case (default: 180s).",
    )
    p.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Number of concurrent case worker processes (default: 1, since Rust already parallelizes inside each case).",
    )
    p.add_argument(
        "--fast-time",
        type=float,
        default=0.65,
        help="Solver Phase A fast nesting time limit per candidate marker in seconds (default: 0.65).",
    )
    p.add_argument(
        "--polish-time",
        type=float,
        default=2.0,
        help="Solver Phase C deep polish time limit per winning marker in seconds (default: 2.0).",
    )
    p.add_argument(
        "--no-cache",
        action="store_true",
        help="Isolate an empty temporary cache per case to measure true cold-start runtime.",
    )
    p.add_argument(
        "--compare",
        type=Path,
        default=None,
        help="Path to a previous `results.json` file to compute Δ efficiency, Δ fabric, and Δ runtime.",
    )
    p.add_argument(
        "--output-dir",
        type=Path,
        default=REPO_ROOT / "benchmarks" / "out",
        help="Root output directory for timestamped results.json, results.csv, report.md.",
    )
    # Internal hidden flags for child subprocess execution
    p.add_argument("--_single-case-in", type=Path, default=None, help=argparse.SUPPRESS)
    p.add_argument("--_single-case-out", type=Path, default=None, help=argparse.SUPPRESS)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    solver_kind = _resolve_solver_kind(args.solver)

    # Internal child worker path
    if args._single_case_in is not None and args._single_case_out is not None:
        sc_dict = json.loads(args._single_case_in.read_text(encoding="utf-8"))
        rec = _execute_single_case(
            sc_dict,
            solver_kind=solver_kind,
            fast_time_sec=args.fast_time,
            polish_time_sec=args.polish_time,
            no_cache=args.no_cache,
        )
        args._single_case_out.write_text(
            json.dumps(rec, ensure_ascii=False), encoding="utf-8"
        )
        return 0

    suites = tuple(s.strip().upper() for s in args.suites.split(",") if s.strip())
    selected_names = [x.strip() for x in args.datasets.split(",") if x.strip()] or None

    exclude_dev = args.exclude_dev or (args.mode == "official" and not selected_names)
    profiles = discover_datasets(
        args.dataset_dir,
        mode="full" if args.mode == "official" else args.mode,
        selected_names=selected_names,
        exclude_dev=exclude_dev,
    )
    if args.mode == "official":
        scenarios = generate_official_3mode_matrix(profiles)
    else:
        scenarios = generate_scenarios(profiles, mode=args.mode, suites=suites)
    if not scenarios:
        print("Không có kịch bản benchmark nào được sinh ra.", file=sys.stderr)
        return 1

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    run_dir = args.output_dir / f"{ts}_{args.mode}_{solver_kind}"
    run_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 96)
    print(
        f"SPaDe Automated Benchmark | solver={solver_kind} | mode={args.mode} | suites={','.join(suites)} | "
        f"datasets={len(profiles)} | cases={len(scenarios)} | workers={args.workers} | "
        f"timeout={args.timeout:g}s | cache={'OFF' if args.no_cache else 'ON'}"
    )
    print(f"Output dir: {run_dir}")
    print("=" * 96, flush=True)

    t0 = time.perf_counter()
    records = run_all_scenarios(
        scenarios,
        solver_kind=solver_kind,
        timeout_sec=args.timeout,
        workers=args.workers,
        fast_time_sec=args.fast_time,
        polish_time_sec=args.polish_time,
        no_cache=args.no_cache,
    )
    wall_sec = time.perf_counter() - t0

    scores = compute_competition_scores(records)
    comparison = (
        compare_with_baseline(records, scores, args.compare)
        if args.compare is not None and args.compare.is_file()
        else None
    )

    meta = {
        "timestamp": ts,
        "solver": solver_kind,
        "mode": args.mode,
        "suites": list(suites),
        "datasets": [p.name for p in profiles],
        "total_cases": len(records),
        "workers": args.workers,
        "timeout_sec": args.timeout,
        "fast_time_sec": args.fast_time,
        "polish_time_sec": args.polish_time,
        "no_cache": args.no_cache,
        "wall_seconds": round(wall_sec, 3),
        "platform": platform.platform(),
        "cpu_count": os.cpu_count(),
        "eps_mm": EPS,
    }

    results_json_path = run_dir / "results.json"
    results_csv_path = run_dir / "results.csv"
    report_md_path = run_dir / "report.md"

    payload = {
        "meta": meta,
        "dataset_profiles": [p.__dict__ for p in profiles],
        "competition_scores": scores,
        "comparison": comparison,
        "cases": records,
    }
    results_json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    write_csv_report(records, results_csv_path)
    write_markdown_report(
        meta=meta,
        profiles=profiles,
        records=records,
        scores=scores,
        comparison=comparison,
        md_path=report_md_path,
    )

    n_pass = sum(1 for r in records if r["status"] == "PASS")
    print("=" * 96)
    print(f"DONE: {n_pass}/{len(records)} PASS in {wall_sec:.2f}s")
    print(f"  JSON   : {results_json_path}")
    print(f"  CSV    : {results_csv_path}")
    print(f"  Report : {report_md_path}")
    print("=" * 96)

    return 0 if n_pass == len(records) else 2


if __name__ == "__main__":
    raise SystemExit(main())
