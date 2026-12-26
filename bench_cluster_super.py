#!/usr/bin/env python3
"""Super-Level Anytime Distributed Cut Order Benchmark via SPaDe Cluster Orchestrator.

Runs a barrier-free, event-driven Anytime LP-Pricing + Multi-Thread Basis Polish loop
dispatched 100% through Orchestrator (`http://127.0.0.1:8700`):
  - Guarantees at least `--min-sec` (default 300s = 5 min) per dataset
  - Stops early once `--stale-sec` (default 60s = 1 min) passes after `--min-sec`
    without > 1 cm (`10 mm`) exact MILP fabric improvement
  - Dynamically tracks Orchestrator's live thread pool (hot-adding nodes scales up live!)
  - Strictly validates every layout (eps = 0.01 mm) & checkpoints best official JSON live
  - Reports 5-dataset core subtotal AND full 11-dataset Section 7 official aggregate!

Usage:
  .venv/bin/python -u bench_cluster_super.py --min-sec 300 --stale-sec 60 --mode free_180
"""

from __future__ import annotations

import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import itertools
import json
import os
from pathlib import Path
import sys
import time
from typing import Any

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linprog, milp

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from backend.spade_engine import (  # noqa: E402
    compute_pattern_hash,
    get_orchestrator_client,
    nest_one_marker_direct,
    ratio_to_tuple,
)
from backend.validator import sort_sizes  # noqa: E402
from validator import aggregate_multi_dataset, validate_cutting_plan  # noqa: E402

DATA_DIR = ROOT / "data" / "dataset-FinalHackathon-main"
CORE_5 = ["228.json", "IN51.json", "44720.json", "9968.json", "dev3-105-pcs.json"]
REST_6 = [
    "232161.json",
    "282626.json",
    "54304.json",
    "PPJ-QJM-002-100CT.json",
    "V3207-BLUE.json",
    "Z80252.json",
]


def solve_exact_milp(
    sizes: list[str],
    ord_vec: list[int],
    pool_best: dict[tuple[tuple[str, int], ...], dict[str, Any]],
    time_limit: float = 2.0,
) -> tuple[list[tuple[tuple[str, int], ...]], list[int], float] | None:
    """Solve exact integer MILP minimizing total fabric (with <=5mm zero-loss marker tie-break)."""
    rts = list(pool_best.keys())
    K = len(rts)
    D = len(sizes)
    if K == 0:
        return None
    vecs = [[dict(rt).get(s, 0) for s in sizes] for rt in rts]
    lengths = np.array([float(pool_best[rt]["length_mm"]) for rt in rts], dtype=np.float64)
    caps = np.array(
        [min(ord_vec[s] // vecs[k][s] for s in range(D) if vecs[k][s] > 0) for k in range(K)],
        dtype=np.float64,
    )
    A_eq = np.hstack([np.array(vecs, dtype=np.float64).T, np.zeros((D, K))])
    A_link = np.hstack([np.eye(K), -np.diag(np.maximum(1.0, caps))])
    cons = [
        LinearConstraint(A_eq, ord_vec, ord_vec),
        LinearConstraint(A_link, -np.inf, 0.0),
    ]
    integrality = np.ones(2 * K, dtype=np.int32)
    bounds = Bounds(np.zeros(2 * K), np.concatenate([caps, np.ones(K)]))

    res = milp(
        c=np.concatenate([lengths, np.full(K, 1e-2)]),
        integrality=integrality,
        bounds=bounds,
        constraints=cons,
        options={"time_limit": time_limit, "mip_rel_gap": 1e-6},
    )
    if not res.success or res.x is None:
        return None

    plies = [int(round(res.x[k])) for k in range(K)]
    for s in range(D):
        if sum(vecs[k][s] * plies[k] for k in range(K)) != ord_vec[s]:
            return None
    fab = float(sum(lengths[k] * plies[k] for k in range(K)))

    # Zero-loss <= 5 mm marker cleanup (safely inside 1 cm official contest tie window)
    n_mkr = sum(1 for p in plies if p > 0)
    if n_mkr > 1:
        cons2 = cons + [LinearConstraint(np.concatenate([lengths, np.zeros(K)]), -np.inf, fab + 5.0)]
        res2 = milp(
            c=np.concatenate([(1e-5 / max(fab, 1.0)) * lengths, np.ones(K)]),
            integrality=integrality,
            bounds=bounds,
            constraints=cons2,
            options={"time_limit": 0.8, "mip_rel_gap": 1e-4},
        )
        if res2.success and res2.x is not None:
            p2 = [int(round(res2.x[k])) for k in range(K)]
            if all(sum(vecs[k][s] * p2[k] for k in range(K)) == ord_vec[s] for s in range(D)):
                f2 = float(sum(lengths[k] * p2[k] for k in range(K)))
                if f2 <= fab + 5.0 and sum(1 for p in p2 if p > 0) < n_mkr:
                    plies, fab = p2, f2

    chosen_rts = [rts[k] for k in range(K) if plies[k] > 0]
    chosen_plies = [plies[k] for k in range(K) if plies[k] > 0]
    return chosen_rts, chosen_plies, fab


def build_official_output(
    chosen_rts: list[tuple[tuple[str, int], ...]],
    chosen_plies: list[int],
    pool_best: dict[tuple[tuple[str, int], ...], dict[str, Any]],
) -> dict[str, Any]:
    pairs = sorted(zip(chosen_rts, chosen_plies), key=lambda x: (-x[1], -sum(c for _, c in x[0])))
    markers = []
    placements = []
    for mid, (rt, p) in enumerate(pairs, start=1):
        markers.append({"marker_id": mid, "spreads": [int(p)]})
        for pl in pool_best[rt]["placements"]:
            placements.append(
                {
                    "marker_id": mid,
                    "set_id": int(pl["set_id"]),
                    "size": str(pl["size"]),
                    "piece_id": str(pl["piece_id"]),
                    "vertices": pl["vertices"],
                }
            )
    return {"markers": markers, "placements": placements}


def run_super_dataset(
    path: Path,
    mode: str,
    min_sec: float,
    stale_sec: float,
    max_sec: float,
    out_dir: Path,
    base_seed: int = 1,
) -> dict[str, Any]:
    t0 = time.perf_counter()
    inp = json.loads(path.read_text(encoding="utf-8"))
    inp_str = json.dumps(inp, separators=(",", ":"))
    pattern_hash = compute_pattern_hash(inp)

    W = float(inp["W"])
    order_raw = {str(s): int(q) for s, q in inp["order"].items() if int(q) > 0}
    sizes = sort_sizes(list(order_raw.keys()))
    D = len(sizes)
    ord_vec = [order_raw[s] for s in sizes]
    pcs_per_size = {
        s: sum(int(p["quantity"]) for p in inp["pieces"] if str(p["size"]) == s)
        for s in sizes
    }
    pcs_vec = [pcs_per_size[s] for s in sizes]
    total_order_area = sum(
        abs(
            sum(
                p["vertices"][i][0] * p["vertices"][i - 1][1]
                - p["vertices"][i][1] * p["vertices"][i - 1][0]
                for i in range(len(p["vertices"]))
            )
        )
        / 2.0
        * int(p["quantity"])
        * order_raw[str(p["size"])]
        for p in inp["pieces"]
        if str(p["size"]) in order_raw
    )

    def _ratio_pcs(rt: tuple[tuple[str, int], ...]) -> int:
        return sum(pcs_per_size[s] * c for s, c in rt)

    # Extended Super-Benchmark mix universe: up to 8 sets / 165 pieces (or up to 35 sets for D=1!)
    max_sets = 35 if D == 1 else 8
    max_pieces = 165
    universe_vecs: list[tuple[int, ...]] = []
    for m_tot in range(1, max_sets + 1):
        for comb in itertools.combinations_with_replacement(range(D), m_tot):
            vl = [0] * D
            for idx in comb:
                vl[idx] += 1
            v = tuple(vl)
            if any(v[i] > ord_vec[i] for i in range(D)):
                continue
            if m_tot > 1 and sum(v[i] * pcs_vec[i] for i in range(D)) > max_pieces:
                continue
            universe_vecs.append(v)

    vec_to_rt = {
        v: tuple((sizes[i], v[i]) for i in range(D) if v[i] > 0)
        for v in universe_vecs
    }

    # Initial warmup queue: all 1..3-set mixes + (1,1,1,1) (or 1..28 sets for D=1)
    init_max = 28 if D == 1 else 3
    init_queue = [
        vec_to_rt[v]
        for v in universe_vecs
        if sum(v) <= init_max or (D > 1 and v == (1,) * D)
    ]
    init_queue.sort(key=lambda rt: (sum(c for _, c in rt), rt))

    orch = get_orchestrator_client()
    if orch is None:
        raise RuntimeError("Orchestrator is not running at SPADE_ORCHESTRATOR (default http://127.0.0.1:8700)!")

    pool_best: dict[tuple[tuple[str, int], ...], dict[str, Any]] = {}
    runs_count: dict[tuple[tuple[str, int], ...], int] = {}
    polish_runs: dict[tuple[tuple[str, int], ...], int] = {}
    busy_rts: set[tuple[tuple[str, int], ...]] = set()

    best_milp_fab = float("inf")
    best_milp_util = 0.0
    best_milp_basis: dict[tuple[tuple[str, int], ...], float] = {}  # rt -> fabric share
    best_official: dict[str, Any] | None = None
    last_improv_ts = time.perf_counter()

    name = path.name
    init_threads = max(4, orch.total_threads())
    print(
        f"\n================ {name} (mode={mode}, min={min_sec:.0f}s, stale={stale_sec:.0f}s, "
        f"universe={len(universe_vecs)}, cluster={init_threads}T) ================",
        flush=True,
    )

    active_futs: dict[Any, tuple[tuple[tuple[str, int], ...], int, str]] = {}
    inflight_threads = 0
    deep_polish_inflight = 0
    seed_seq = 0
    total_jobs_done = 0
    last_cluster_check = 0.0
    cluster_threads = init_threads
    last_heartbeat_log = time.perf_counter()

    def _refresh_milp_and_checkpoint() -> None:
        nonlocal best_milp_fab, best_milp_util, best_milp_basis, best_official, last_improv_ts
        sol = solve_exact_milp(sizes, ord_vec, pool_best, time_limit=1.5)
        if sol is None:
            return
        c_rts, c_plies, fab = sol
        util = total_order_area / (fab * W) * 100.0
        best_milp_basis = {
            rt: (float(pool_best[rt]["length_mm"]) * p) / max(fab, 1.0)
            for rt, p in zip(c_rts, c_plies)
        }
        # Improvement threshold: strictly > 10 mm (1 cm) fabric saved!
        if fab < best_milp_fab - 10.0:
            prev_u = best_milp_util
            best_milp_fab = fab
            best_milp_util = util
            last_improv_ts = time.perf_counter()
            best_official = build_official_output(c_rts, c_plies, pool_best)
            out_path = out_dir / name
            out_path.write_text(json.dumps(best_official), encoding="utf-8")
            el = time.perf_counter() - t0
            mkrs = " ; ".join(
                f"{dict(rt)}x{p}({pool_best[rt]['efficiency_pct']:.2f}%)"
                for rt, p in sorted(zip(c_rts, c_plies), key=lambda x: -x[1])
            )
            delta = f"+{util - prev_u:.3f}%" if prev_u > 0 else "init"
            print(
                f"  [t={el:5.1f}s] NEW BEST {name}: util={util:.3f}% ({delta}) fab={fab/1000:.2f}m "
                f"mkrs={len(c_rts)} pool={len(pool_best)} jobs={total_jobs_done} | {mkrs}",
                flush=True,
            )

    def _pick_next_job(avail_threads: int) -> tuple[tuple[tuple[str, int], ...], float, int, list[list[dict[str, Any]]] | None, str] | None:
        nonlocal deep_polish_inflight

        # 1. Warmup initial 1..3-set queue (1T fast screen)
        if init_queue and avail_threads >= 1:
            rt = init_queue.pop(0)
            t_j = max(1.4, min(3.2, 2.2 * _ratio_pcs(rt) / 45.0))
            return rt, t_j, 1, None, "init"

        # 2. Track B: Dedicated 4T Deep Polish on MILP basis winners (up to 2 concurrent, max ~40% of cluster)
        max_deep_conc = max(1, min(3, cluster_threads // 8))
        if (
            best_milp_basis
            and avail_threads >= 4
            and deep_polish_inflight < max_deep_conc
            and (time.perf_counter() - t0) >= 20.0
        ):
            # Pick highest-impact MILP basis marker with fewest deep polish runs that isn't busy
            basis_cands = [
                (polish_runs.get(rt, 0), -share, rt)
                for rt, share in best_milp_basis.items()
                if rt not in busy_rts and share >= 0.04
            ]
            basis_cands.sort()
            if basis_cands:
                p_cnt, _, chosen_rt = basis_cands[0]
                # Progressive deep polish: 10s -> 15s -> 22s -> 28s at 4T (40-112 core-sec!)
                t_pol = min(28.0, 10.0 + 5.5 * p_cnt)
                # Alternate Hybrid Warm-Start (even threads warm, odd threads fresh) and pure Fresh!
                st_src = [pool_best[chosen_rt]["placements"]] if (p_cnt % 3 != 2) else None
                return chosen_rt, t_pol, 4, st_src, "deep_polish"

        # 3. Track A: Continuous LP Dual Shadow-Price Column Generation (discovers 4..8-set --stitch & refines near-basis!)
        if not pool_best:
            return None
        done_rts = list(pool_best.keys())
        done_vecs = [tuple(dict(rt).get(s, 0) for s in sizes) for rt in done_rts]
        vec_to_done = {done_vecs[i]: done_rts[i] for i in range(len(done_rts))}

        A_eq = np.array(done_vecs, dtype=np.float64).T
        c_lp = np.array([float(pool_best[rt]["length_mm"]) for rt in done_rts], dtype=np.float64)
        lp_res = linprog(c_lp, A_eq=A_eq, b_eq=np.array(ord_vec, dtype=np.float64), method="highs")
        if lp_res.status != 0 or lp_res.eqlin is None or lp_res.eqlin.marginals is None:
            return None
        prices = np.asarray(lp_res.eqlin.marginals, dtype=np.float64)
        if float(np.sum(prices)) < 0.0:
            prices = -prices

        best_choice: tuple[float, tuple[tuple[str, int], ...], list[list[dict[str, Any]]] | None, bool] | None = None
        for v in universe_vecs:
            rt = vec_to_rt[v]
            if rt in busy_rts:
                continue
            worth = float(sum(prices[i] * v[i] for i in range(D)))
            if worth <= 1.0:
                continue
            n_r = runs_count.get(rt, 0)
            if v in vec_to_done:
                cur_L = float(pool_best[rt]["length_mm"])
                hope = 0.022 / ((1 + n_r) ** 0.55)
                score = (cur_L - worth) / worth - hope
                st_src = [pool_best[rt]["placements"]] if (n_r % 3 != 0) else None
                is_new = False
            else:
                best_ab = None
                for a_v in done_vecs:
                    b_v = tuple(v[i] - a_v[i] for i in range(D))
                    if min(b_v) >= 0 and b_v in vec_to_done:
                        a_rt, b_rt = vec_to_done[a_v], vec_to_done[b_v]
                        est_L = float(pool_best[a_rt]["length_mm"]) + float(pool_best[b_rt]["length_mm"])
                        if best_ab is None or est_L < best_ab[0]:
                            best_ab = (est_L, a_rt, b_rt)
                if best_ab is None:
                    continue
                est_L, a_rt, b_rt = best_ab
                hope = 0.024 / ((1 + n_r) ** 0.55)
                score = (est_L - worth) / worth - hope
                st_src = [pool_best[a_rt]["placements"], pool_best[b_rt]["placements"]]
                is_new = True

            if best_choice is None or score < best_choice[0]:
                best_choice = (score, rt, st_src, is_new)

        if best_choice is None:
            return None
        _, chosen_rt, st_src, is_new = best_choice
        n_r = runs_count.get(chosen_rt, 0)
        n_pcs = _ratio_pcs(chosen_rt)
        if is_new:
            req_th = 2 if avail_threads >= 2 else 1
            t_j = max(3.0, min(7.5, 4.5 * max(0.7, n_pcs / 60.0)))
            tag = "lp_stitch"
        else:
            req_th = 4 if (n_r >= 3 and avail_threads >= 4) else (2 if avail_threads >= 2 else 1)
            t_j = min(18.0, (3.2 + 2.5 * n_r) * max(0.7, min(1.4, n_pcs / 55.0)))
            tag = "lp_refine"
        return chosen_rt, t_j, req_th, st_src, tag

    # Pool generous enough to accommodate hot-added cluster nodes (up to 64 concurrent dispatches)
    with ThreadPoolExecutor(max_workers=64) as pool:
        while True:
            now = time.perf_counter()
            elapsed = now - t0
            since_improv = now - last_improv_ts

            # Periodically refresh live cluster thread capacity (supports hot-adding nodes!)
            if now - last_cluster_check >= 10.0:
                live_th = orch.total_threads()
                if live_th > 0:
                    cluster_threads = live_th
                last_cluster_check = now

            should_stop = (
                (elapsed >= min_sec and since_improv >= stale_sec)
                or elapsed >= max_sec
            )

            # Periodic status heartbeat every 45s so progress is always visible
            if now - last_heartbeat_log >= 45.0:
                print(
                    f"  [t={elapsed:5.1f}s] heartbeat {name}: best={best_milp_util:.3f}% "
                    f"(stale={since_improv:.0f}s/{stale_sec:.0f}s) pool={len(pool_best)} "
                    f"jobs={total_jobs_done} inflight={inflight_threads}/{cluster_threads}T",
                    flush=True,
                )
                last_heartbeat_log = now

            if not should_stop:
                while inflight_threads < cluster_threads:
                    avail = cluster_threads - inflight_threads
                    nxt = _pick_next_job(avail)
                    if nxt is None:
                        break
                    rt, t_j, req_th, st_blocks, tag = nxt
                    seed_seq += 1
                    busy_rts.add(rt)
                    inflight_threads += req_th
                    if tag == "deep_polish":
                        deep_polish_inflight += 1
                    fut = pool.submit(
                        nest_one_marker_direct,
                        inp,
                        inp_str,
                        pattern_hash,
                        dict(rt),
                        mode,
                        t_j,
                        req_th,
                        base_seed * 10000 + seed_seq * 31,
                        None,
                        st_blocks,
                        "polish" if req_th >= 2 else "fast",
                        False,  # uncached pure super benchmark!
                        None,
                        orch,
                    )
                    active_futs[fut] = (rt, req_th, tag)

            if not active_futs:
                break

            done_set, _ = wait(active_futs.keys(), timeout=2.0, return_when=FIRST_COMPLETED)
            any_improved = False
            for fut in done_set:
                rt, req_th, tag = active_futs.pop(fut)
                busy_rts.discard(rt)
                inflight_threads = max(0, inflight_threads - req_th)
                if tag == "deep_polish":
                    deep_polish_inflight = max(0, deep_polish_inflight - 1)
                    polish_runs[rt] = polish_runs.get(rt, 0) + 1
                runs_count[rt] = runs_count.get(rt, 0) + 1
                total_jobs_done += 1
                try:
                    res = fut.result()
                except Exception:
                    res = None
                if res is not None and (rt not in pool_best or float(res["length_mm"]) < float(pool_best[rt]["length_mm"]) - 1e-4):
                    pool_best[rt] = res
                    any_improved = True

            if any_improved or (best_official is None and not init_queue):
                _refresh_milp_and_checkpoint()

    # Final exact MILP + strict independent root validator.py verification
    final_sol = solve_exact_milp(sizes, ord_vec, pool_best, time_limit=5.0)
    assert final_sol is not None, f"Failed to find exact MILP plan for {name}"
    c_rts, c_plies, _ = final_sol
    final_out = build_official_output(c_rts, c_plies, pool_best)
    total_sec = time.perf_counter() - t0
    val = validate_cutting_plan(inp, final_out, mode=mode, elapsed_sec=total_sec)
    assert val["valid"], f"Final validation failed for {name}: {val['errors']}"

    (out_dir / name).write_text(json.dumps(final_out), encoding="utf-8")
    k = val["kpis"]
    mkrs = " ; ".join(
        f"{m['ratio']}x{m['total_plies']}({m['util_pct']:.2f}%)"
        for m in val["markers_summary"]
    )
    print(
        f"DONE {name:22} valid={val['valid']} util={k['overall_util_pct']:.3f}% "
        f"fab={k['total_fabric_m']:.2f}m mkr={k['num_markers']}/spr={k['num_spreads']} "
        f"pool={len(pool_best)} jobs={total_jobs_done} sec={total_sec:.1f}s | {mkrs}",
        flush=True,
    )
    return val


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode", default="free_180", choices=("free_180", "set_one_way", "all_one_way"))
    p.add_argument("--min-sec", type=float, default=300.0, help="minimum seconds per dataset (default 300 = 5m)")
    p.add_argument("--stale-sec", type=float, default=60.0, help="stop after min-sec if no improvement for this many sec (default 60 = 1m)")
    p.add_argument("--max-sec", type=float, default=900.0, help="hard safety cap per dataset (default 900 = 15m)")
    p.add_argument("--out-dir", default=str(ROOT / "reports" / "super_bench"))
    p.add_argument("--only", nargs="*", help="optional list of dataset filenames to run")
    p.add_argument("--seed", type=int, default=1)
    args = p.parse_args()

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    files = args.only if args.only else (CORE_5 + REST_6)

    orch = get_orchestrator_client()
    if orch is None:
        print("ERROR: Orchestrator offline! Start it with `./cluster.sh start`.", file=sys.stderr)
        sys.exit(1)
    st = orch.get_status() or {}
    print(
        f"=== SUPER CLUSTER BENCHMARK STARTING ===\n"
        f"Cluster: {st.get('online_nodes')}/{st.get('total_nodes')} nodes | "
        f"{st.get('total_max_threads')}T total | mode={args.mode} | "
        f"min={args.min_sec:.0f}s | stale={args.stale_sec:.0f}s | datasets={len(files)}",
        flush=True,
    )

    all_vals: list[dict[str, Any]] = []
    core_vals: list[dict[str, Any]] = []
    summary_log = out_dir / "summary.jsonl"

    for fn in files:
        path = DATA_DIR / fn
        if not path.is_file():
            print(f"SKIP missing {path}", flush=True)
            continue
        val = run_super_dataset(
            path=path,
            mode=args.mode,
            min_sec=args.min_sec,
            stale_sec=args.stale_sec,
            max_sec=args.max_sec,
            out_dir=out_dir,
            base_seed=args.seed,
        )
        all_vals.append(val)
        if fn in CORE_5:
            core_vals.append(val)
        with summary_log.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"dataset": fn, "valid": val["valid"], "kpis": val["kpis"]}) + "\n")

        if len(core_vals) == len(CORE_5) and fn == CORE_5[-1]:
            c_agg = aggregate_multi_dataset(core_vals)
            print(
                f"\n>>> CORE-5 SUBTOTAL: valid={c_agg['valid_datasets']}/{c_agg['total_datasets']} "
                f"COMBINED_UTIL={c_agg['combined_util_pct']:.3f}% fab={c_agg['total_fabric_m']:.2f}m "
                f"mkrs={c_agg['total_markers']} time={c_agg['total_time_min']:.2f}m <<<\n",
                flush=True,
            )

    if all_vals:
        agg = aggregate_multi_dataset(all_vals)
        print(
            f"\n==================== FINAL ALL-{len(all_vals)} AGGREGATE ====================\n"
            f"{json.dumps(agg, indent=2)}\n"
            f"==================================================================",
            flush=True,
        )
        (out_dir / "aggregate.json").write_text(json.dumps(agg, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
