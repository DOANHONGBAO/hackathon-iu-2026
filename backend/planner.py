"""3-Phase Cut Order Planning Engine (Smart Candidate Pool + HiGHS MILP + Deep Polish).

Generates at least 3 distinct, 100% validated Cutting Plan strategies:
  1. Phương án 1 — Thuần tối ưu hiệu suất vải (Pure Fabric Efficiency)
  2. Phương án 2 — Cân bằng hiệu suất & số lượng sơ đồ (Balanced Pareto)
  3. Phương án 3 — Ít sơ đồ nhất (hiệu suất vẫn tốt) (Minimal Markers)

Also implements Secondary Feature (Section 1.3): Single-Marker Nesting by Known or
Auto-Suggested Size Ratio.
"""

from __future__ import annotations

import itertools
import math
import time
from collections import defaultdict
from functools import reduce
from typing import Any, Callable

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from backend.spade_engine import (
    get_cpu_count,
    nest_markers_batch,
    nest_single_marker,
    ratio_to_tuple,
)
from backend.validator import (
    EPS,
    polygon_area_mm2,
    sort_sizes,
    summarize_input,
    validate_cutting_plan,
    validate_input_schema,
    validate_marker_placements,
)


def _largest_remainder_round(weights: list[float], target_sum: int, caps: list[int]) -> list[int]:
    """Allocate `target_sum` integer sets proportionally to `weights`, respecting per-size `caps`."""
    n = len(weights)
    if target_sum <= 0 or n == 0:
        return [0] * n
    tot_w = sum(weights)
    if tot_w <= 0:
        return [0] * n
    exact = [w / tot_w * target_sum for w in weights]
    vals = [min(caps[i], int(math.floor(exact[i]))) for i in range(n)]
    rem = target_sum - sum(vals)
    # Assign remainder to largest fractional parts with remaining capacity
    fracs = sorted(range(n), key=lambda i: -(exact[i] - vals[i]))
    while rem > 0:
        progressed = False
        for i in fracs:
            if rem <= 0:
                break
            if vals[i] < caps[i]:
                vals[i] += 1
                rem -= 1
                progressed = True
        if not progressed:
            break
    return vals


def _compute_size_areas(inp: dict[str, Any]) -> dict[str, float]:
    areas: dict[str, float] = defaultdict(float)
    for p in inp["pieces"]:
        areas[str(p["size"])] += polygon_area_mm2(p["vertices"]) * int(p["quantity"])
    return dict(areas)


def _gcd_list(vals: list[int]) -> int:
    nonzero = [v for v in vals if v > 0]
    if not nonzero:
        return 1
    return reduce(math.gcd, nonzero)


def generate_candidate_ratios(
    inp: dict[str, Any],
    effective_max_sets: int,
    max_table_length: float | None = None,
    max_pool_size: int = 38,
) -> list[dict[str, int]]:
    """Phase A: Build a high-value, diverse, feasibility-guaranteed candidate marker pool."""
    W = float(inp["W"])
    order_raw = {str(s): int(q) for s, q in inp["order"].items() if int(q) > 0}
    sizes = sort_sizes(list(order_raw.keys()))
    D = len(sizes)
    ord_vec = [order_raw[s] for s in sizes]
    total_order = sum(ord_vec)
    size_areas = _compute_size_areas(inp)
    area_vec = [size_areas[s] for s in sizes]

    cap_sets = max(1, min(int(effective_max_sets), total_order))

    def _est_len(vec: tuple[int, ...]) -> float:
        a = sum(vec[i] * area_vec[i] for i in range(D))
        return a / (0.80 * W) if W > 0 else float("inf")

    def _valid_vec(vec: tuple[int, ...], allow_borderline: bool = True) -> bool:
        s = sum(vec)
        if s < 1 or s > cap_sets:
            return False
        for i in range(D):
            if vec[i] < 0 or vec[i] > ord_vec[i]:
                return False
        if max_table_length is not None and s > 1:
            margin = 1.15 if allow_borderline else 1.02
            if _est_len(vec) > max_table_length * margin:
                return False
        return True

    # Ordered tiers so the highest-leverage candidates are always kept under max_pool_size
    tier1: list[tuple[int, ...]] = []  # Guaranteed feasibility (single-size 1 & 2 sets)
    tier2: list[tuple[int, ...]] = []  # Proportional backbone + GCD + residual peeling
    tier3: list[tuple[int, ...]] = []  # 0/1 combinations + ±1 backbone perturbations
    tier4: list[tuple[int, ...]] = []  # Extra pair / high-multiplicity ratios

    # Tier 1: Single-size 1-set (ALWAYS feasible!) + 2-set / divisors if allowed
    for i in range(D):
        v1 = tuple(1 if j == i else 0 for j in range(D))
        tier1.append(v1)
        if cap_sets >= 2 and ord_vec[i] >= 2:
            v2 = tuple(2 if j == i else 0 for j in range(D))
            if _valid_vec(v2):
                tier1.append(v2)

    # Special case D == 1 (e.g., dev3-105-pcs.json): prioritize exact divisors (e.g. 15, 21, 7, 5) first!
    if D == 1:
        q = ord_vec[0]
        for d in sorted(range(1, min(q, cap_sets) + 1), reverse=True):
            if q % d == 0 and _valid_vec((d,)):
                tier1.append((d,))
        for m in range(min(cap_sets, q), 0, -1):
            v = (m,)
            if _valid_vec(v):
                tier2.append(v)
    else:
        # Exact GCD-reduced order ratio
        g = _gcd_list(ord_vec)
        gcd_vec = tuple(v // g for v in ord_vec)
        if _valid_vec(gcd_vec):
            tier2.append(gcd_vec)

        # Tier 2: Proportional order-aligned ratios for m = cap_sets down to 2
        backbones: list[tuple[int, ...]] = []
        for m in range(cap_sets, 1, -1):
            lr = tuple(_largest_remainder_round([float(x) for x in ord_vec], m, ord_vec))
            if _valid_vec(lr):
                tier2.append(lr)
                backbones.append(lr)

            # Floor / ceil variants
            exact = [ord_vec[i] / total_order * m for i in range(D)]
            fl = tuple(min(ord_vec[i], int(math.floor(exact[i]))) for i in range(D))
            cl = tuple(min(ord_vec[i], int(math.ceil(exact[i]))) for i in range(D))
            if _valid_vec(fl):
                tier2.append(fl)
            if _valid_vec(cl):
                tier2.append(cl)

        # Residual peeling from top 4 distinct backbone ratios
        seen_bb: list[tuple[int, ...]] = []
        for bb in backbones:
            if bb not in seen_bb:
                seen_bb.append(bb)
            if len(seen_bb) >= 4:
                break
        for bb in seen_bb:
            max_plies = min(ord_vec[i] // bb[i] for i in range(D) if bb[i] > 0)
            if max_plies >= 1:
                rem = [ord_vec[i] - max_plies * bb[i] for i in range(D)]
                tot_rem = sum(rem)
                if tot_rem > 0:
                    # Exact GCD of residual
                    gr = _gcd_list(rem)
                    rem_gcd = tuple(r // gr for r in rem)
                    if _valid_vec(rem_gcd):
                        tier2.append(rem_gcd)
                    for m_rem in (min(cap_sets, tot_rem), min(cap_sets, max(2, sum(1 for r in rem if r > 0))), 3, 2):
                        if 1 <= m_rem <= tot_rem:
                            rv = tuple(_largest_remainder_round([float(r) for r in rem], m_rem, rem))
                            if _valid_vec(rv):
                                tier2.append(rv)

            # Also try peeling (max_plies - 1) or half-order residuals
            if max_plies >= 2:
                half_p = max_plies // 2
                rem2 = [ord_vec[i] - half_p * bb[i] for i in range(D)]
                if sum(rem2) > 0:
                    rv2 = tuple(_largest_remainder_round([float(r) for r in rem2], min(cap_sets, sum(rem2)), rem2))
                    if _valid_vec(rv2):
                        tier3.append(rv2)

        # Tier 3: All valid 0/1 combinations of active sizes (up to 4 sizes -> 15 vectors)
        if D <= 6:
            for bits in itertools.product((0, 1), repeat=D):
                if sum(bits) >= 2 and _valid_vec(bits):
                    tier3.append(bits)

        # ±1 swap perturbations on top 2 backbones for zero-tail MILP flexibility
        for bb in seen_bb[:2]:
            for i in range(D):
                for j in range(D):
                    if i == j or bb[j] <= 0:
                        continue
                    lst = list(bb)
                    lst[i] += 1
                    lst[j] -= 1
                    vt = tuple(lst)
                    if _valid_vec(vt):
                        tier3.append(vt)

        # Tier 4: Pure single-size high-set markers (m = 3, 4, cap_sets) for leftover heavy sizes
        for i in range(D):
            for m in (3, 4, min(cap_sets, 6)):
                if m <= cap_sets and m <= ord_vec[i]:
                    vm = tuple(m if j == i else 0 for j in range(D))
                    if _valid_vec(vm):
                        tier4.append(vm)

    # Deduplicate while preserving priority order
    final_vecs: list[tuple[int, ...]] = []
    seen: set[tuple[int, ...]] = set()
    for tier in (tier1, tier2, tier3, tier4):
        for v in tier:
            if v not in seen:
                seen.add(v)
                final_vecs.append(v)
                if len(final_vecs) >= max_pool_size:
                    break
        if len(final_vecs) >= max_pool_size:
            break

    return [{sizes[i]: v[i] for i in range(D) if v[i] > 0} for v in final_vecs]


def _split_plies_into_spreads(total_plies: int, max_plies_per_spread: int | None) -> list[int]:
    """Split total plies into valid spreads <= max_plies_per_spread (e.g., 100, cap=80 -> [80, 20])."""
    if total_plies <= 0:
        return []
    if max_plies_per_spread is None or total_plies <= max_plies_per_spread:
        return [int(total_plies)]
    cap = max(1, int(max_plies_per_spread))
    full, rem = divmod(int(total_plies), cap)
    spreads = [cap] * full
    if rem > 0:
        spreads.append(rem)
    return spreads


def _solve_milp_instance(
    sizes: list[str],
    ord_vec: list[int],
    cand_vecs: list[list[int]],
    cand_lengths: list[float],
    cost_p: np.ndarray,
    cost_y: np.ndarray,
    max_fabric: float | None = None,
    max_markers: int | None = None,
    excluded_marker_sets: list[frozenset[int]] | None = None,
) -> tuple[list[int], float, int] | None:
    """Solve single MILP over candidate markers using SciPy HiGHS."""
    K = len(cand_vecs)
    D = len(sizes)
    if K == 0:
        return None

    # Upper bound U_k on plies for each candidate
    U = []
    for k in range(K):
        ub = min(ord_vec[s] // cand_vecs[k][s] for s in range(D) if cand_vecs[k][s] > 0)
        U.append(max(0, int(ub)))

    # Variables: [p_0..p_{K-1}, y_0..y_{K-1}]
    c = np.concatenate([cost_p, cost_y]).astype(np.float64)
    integrality = np.ones(2 * K, dtype=np.int32)
    lb = np.zeros(2 * K, dtype=np.float64)
    ub = np.concatenate([np.array(U, dtype=np.float64), np.ones(K, dtype=np.float64)])

    rows: list[np.ndarray] = []
    row_lb: list[float] = []
    row_ub: list[float] = []

    # 1. Exact order equality: sum_k a_{k,s} * p_k == ord_vec[s]
    for s in range(D):
        r = np.zeros(2 * K, dtype=np.float64)
        for k in range(K):
            r[k] = float(cand_vecs[k][s])
        rows.append(r)
        row_lb.append(float(ord_vec[s]))
        row_ub.append(float(ord_vec[s]))

    # 2. Linking constraints: p_k - U_k * y_k <= 0  AND  y_k <= p_k (so y_k=1 iff p_k>=1)
    for k in range(K):
        r_hi = np.zeros(2 * K, dtype=np.float64)
        r_hi[k] = 1.0
        r_hi[K + k] = -float(max(1, U[k]))
        rows.append(r_hi)
        row_lb.append(-np.inf)
        row_ub.append(0.0)

        r_lo = np.zeros(2 * K, dtype=np.float64)
        r_lo[k] = -1.0
        r_lo[K + k] = 1.0
        rows.append(r_lo)
        row_lb.append(-np.inf)
        row_ub.append(0.0)

    # 3. Optional total fabric upper bound
    if max_fabric is not None:
        r_f = np.zeros(2 * K, dtype=np.float64)
        for k in range(K):
            r_f[k] = float(cand_lengths[k])
        rows.append(r_f)
        row_lb.append(-np.inf)
        row_ub.append(float(max_fabric))

    # 4. Optional marker count upper bound
    if max_markers is not None:
        r_m = np.zeros(2 * K, dtype=np.float64)
        r_m[K:] = 1.0
        rows.append(r_m)
        row_lb.append(-np.inf)
        row_ub.append(float(max_markers))

    # 5. No-good cuts to exclude previously selected binary marker supports
    for ex_set in excluded_marker_sets or []:
        if not ex_set:
            continue
        # sum_{k in ex_set} y_k - sum_{k not in ex_set} y_k <= |ex_set| - 1
        r_ng = np.zeros(2 * K, dtype=np.float64)
        for k in range(K):
            r_ng[K + k] = 1.0 if k in ex_set else -1.0
        rows.append(r_ng)
        row_lb.append(-np.inf)
        row_ub.append(float(len(ex_set) - 1))

    A = np.vstack(rows)
    res = milp(
        c=c,
        integrality=integrality,
        bounds=Bounds(lb, ub),
        constraints=LinearConstraint(A, row_lb, row_ub),
        options={"time_limit": 5.0, "mip_rel_gap": 1e-6},
    )
    if not res.success or res.x is None:
        return None

    plies = [int(round(res.x[k])) for k in range(K)]
    # Verify exact order equality after rounding
    for s in range(D):
        got = sum(cand_vecs[k][s] * plies[k] for k in range(K))
        if got != ord_vec[s]:
            return None

    total_fab = sum(cand_lengths[k] * plies[k] for k in range(K))
    n_markers = sum(1 for p in plies if p > 0)
    return plies, total_fab, n_markers


def _build_plan_output_json(
    plies_by_cand: list[tuple[tuple[tuple[str, int], ...], int]],
    nested_map: dict[tuple[tuple[str, int], ...], dict[str, Any]],
    spread_cap: int | None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Assemble official Output JSON (`markers`, `placements`) + rich UI placements."""
    # Sort markers largest total plies first for clean factory presentation
    ordered = sorted(plies_by_cand, key=lambda x: (-x[1], -sum(c for _, c in x[0])))

    official_markers: list[dict[str, Any]] = []
    official_placements: list[dict[str, Any]] = []
    ui_placements: list[dict[str, Any]] = []

    for idx, (rt, total_plies) in enumerate(ordered, start=1):
        spreads = _split_plies_into_spreads(total_plies, spread_cap)
        official_markers.append({"marker_id": idx, "spreads": spreads})
        nest = nested_map[rt]
        for pl in nest["placements"]:
            official_placements.append(
                {
                    "marker_id": idx,
                    "set_id": int(pl["set_id"]),
                    "size": str(pl["size"]),
                    "piece_id": str(pl["piece_id"]),
                    "vertices": pl["vertices"],
                }
            )
            ui_placements.append(
                {
                    "marker_id": idx,
                    "set_id": int(pl["set_id"]),
                    "size": str(pl["size"]),
                    "piece_id": str(pl["piece_id"]),
                    "angle_deg": int(pl.get("angle_deg", 0)),
                    "locked": bool(pl.get("locked", False)),
                    "vertices": pl["vertices"],
                }
            )

    official = {"markers": official_markers, "placements": official_placements}
    return official, ui_placements


def run_cut_order_plan(
    inp: dict[str, Any],
    direction_mode: str = "free_180",
    max_plies_per_spread: int | None = None,
    max_sets_per_marker: int | None = None,
    max_table_length: float | None = None,
    fast_time_sec: float = 0.85,
    polish_time_sec: float = 3.0,
    piece_angles: dict[str, int] | None = None,
    progress_cb: Callable[[str, int, str], None] | None = None,
) -> dict[str, Any]:
    """Execute the full 3-Phase Cut Order Planning Engine and return 3 validated plans."""
    t_start = time.perf_counter()

    def _emit(phase: str, pct: int, msg: str) -> None:
        if progress_cb:
            progress_cb(phase, pct, msg)

    schema_errs = validate_input_schema(inp)
    if schema_errs:
        raise ValueError("File đầu vào không hợp lệ: " + "; ".join(schema_errs))

    W = float(inp["W"])
    order_raw = {str(s): int(q) for s, q in inp["order"].items() if int(q) > 0}
    sizes = sort_sizes(list(order_raw.keys()))
    ord_vec = [order_raw[s] for s in sizes]
    total_order = sum(ord_vec)
    size_areas = _compute_size_areas(inp)
    min_size_area = min(size_areas[s] for s in sizes)
    pcs_per_size: dict[str, int] = defaultdict(int)
    for p in inp["pieces"]:
        sz = str(p["size"])
        if sz in order_raw:
            pcs_per_size[sz] += int(p["quantity"])
    avg_pcs_per_set = sum(pcs_per_size[s] * order_raw[s] for s in sizes) / max(1, total_order)

    # Determine effective_max_sets (strictly enforce user value if provided; otherwise scale cleanly
    # by pieces/set so small-piece datasets like dev3 (4 pcs/set) unlock 15-21 set mega-markers!)
    if max_sets_per_marker is not None:
        effective_max_sets = max(1, min(int(max_sets_per_marker), total_order))
    else:
        piece_aware_cap = min(24, max(10, int(110 // max(1.0, avg_pcs_per_set)))) if len(sizes) == 1 else min(12, max(10, int(180 // max(1.0, avg_pcs_per_set))))
        if max_table_length is not None:
            min_1set_len = min_size_area / (0.88 * W)
            cap_by_len = max(1, int(max_table_length / max(min_1set_len, 1.0)))
            effective_max_sets = max(1, min(piece_aware_cap, cap_by_len, total_order))
        else:
            effective_max_sets = max(1, min(piece_aware_cap, total_order))

    # ------------------------------------------------------------------
    # PHASE A: Smart Candidate Pool Generation + Parallel Fast Nesting
    # ------------------------------------------------------------------
    _emit("phase_a", 10, "Đang sinh tập tỷ lệ cỡ ứng viên & lọc ước lượng chiều dài...")
    cand_ratios = generate_candidate_ratios(
        inp=inp,
        effective_max_sets=effective_max_sets,
        max_table_length=max_table_length,
        max_pool_size=36,
    )

    _emit(
        "phase_a",
        22,
        f"Đang giác nhanh song song {len(cand_ratios)} sơ đồ ứng viên bằng SPaDe Rust...",
    )
    fast_results = nest_markers_batch(
        inp=inp,
        ratios=cand_ratios,
        direction_mode=direction_mode,
        quality="fast",
        time_limit_sec=fast_time_sec,
        max_table_length=max_table_length,
        threads_per_job=1,
        pool_threads=get_cpu_count(),
        piece_angles=piece_angles,
    )

    # Filter out candidates exceeding user's max_table_length
    valid_rt_list: list[tuple[tuple[str, int], ...]] = []
    valid_vecs: list[list[int]] = []
    valid_lengths: list[float] = []

    for r in cand_ratios:
        rt = ratio_to_tuple(r)
        if rt not in fast_results or rt in valid_rt_list:
            continue
        L_mm = float(fast_results[rt]["length_mm"])
        if max_table_length is not None and L_mm > max_table_length + EPS:
            continue
        valid_rt_list.append(rt)
        r_dict = dict(rt)
        valid_vecs.append([r_dict.get(s, 0) for s in sizes])
        valid_lengths.append(L_mm)

    # Check if every active size is coverable under max_table_length
    for s_idx, sz in enumerate(sizes):
        if not any(v[s_idx] > 0 for v in valid_vecs):
            single_rt = ((sz, 1),)
            single_L = fast_results.get(single_rt, {}).get("length_mm", 0.0)
            raise ValueError(
                f"Không thể lập kế hoạch với chiều dài bàn cắt {max_table_length:g} mm: "
                f"chỉ riêng 1 bộ cỡ {sz} đã dài tối thiểu {single_L:.1f} mm."
            )

    # ------------------------------------------------------------------
    # PHASE B: MILP Optimization for 3 Distinct Cutting Plan Strategies
    # ------------------------------------------------------------------
    _emit("phase_b", 58, f"Đang tối ưu MILP (HiGHS) trên {len(valid_rt_list)} sơ đồ hợp lệ...")
    K = len(valid_rt_list)
    L_arr = np.array(valid_lengths, dtype=np.float64)
    ones_y = np.ones(K, dtype=np.float64)

    # Plan 1: Pure Fabric Efficiency
    sol1 = _solve_milp_instance(
        sizes,
        ord_vec,
        valid_vecs,
        valid_lengths,
        cost_p=L_arr,
        cost_y=1e-2 * ones_y,
    )
    if sol1 is None:
        raise ValueError("MILP không tìm được lời giải khớp chính xác đơn hàng với các ràng buộc đã nhập.")

    plies1, f_opt, m1 = sol1
    sig1 = tuple(plies1)
    sup1 = frozenset(k for k, p in enumerate(plies1) if p > 0)

    # Plan 2: Balanced Efficiency & Marker Count (Pareto intermediate)
    sol2 = None
    for lam_frac in (0.004, 0.008, 0.015, 0.025, 0.045, 0.08):
        cand = _solve_milp_instance(
            sizes,
            ord_vec,
            valid_vecs,
            valid_lengths,
            cost_p=L_arr,
            cost_y=(lam_frac * f_opt) * ones_y,
        )
        if cand is not None and tuple(cand[0]) != sig1:
            # Prefer a candidate with strictly fewer markers than Plan 1 if available
            if cand[2] < m1:
                sol2 = cand
                break
            if sol2 is None:
                sol2 = cand

    if sol2 is None and m1 > 1:
        sol2 = _solve_milp_instance(
            sizes,
            ord_vec,
            valid_vecs,
            valid_lengths,
            cost_p=L_arr,
            cost_y=1e-2 * ones_y,
            max_markers=m1 - 1,
        )
    if sol2 is None:
        # Guarantee distinct alternative via no-good cut on Plan 1
        sol2 = _solve_milp_instance(
            sizes,
            ord_vec,
            valid_vecs,
            valid_lengths,
            cost_p=L_arr,
            cost_y=(0.01 * f_opt) * ones_y,
            excluded_marker_sets=[sup1],
        )

    # Plan 3: Minimal Markers (Good Efficiency)
    used_sigs = {sig1}
    used_sups = [sup1]
    if sol2 is not None:
        used_sigs.add(tuple(sol2[0]))
        used_sups.append(frozenset(k for k, p in enumerate(sol2[0]) if p > 0))

    sol3 = None
    tiny_fab_weight = (1e-6 / max(f_opt, 1.0)) * L_arr
    # First try minimizing markers within +3%, +6%, +12%, then unconstrained
    for bound_mult in (1.03, 1.06, 1.12, None):
        max_f = f_opt * bound_mult if bound_mult is not None else None
        cand = _solve_milp_instance(
            sizes,
            ord_vec,
            valid_vecs,
            valid_lengths,
            cost_p=tiny_fab_weight,
            cost_y=ones_y,
            max_fabric=max_f,
        )
        if cand is not None and tuple(cand[0]) not in used_sigs:
            sol3 = cand
            break

    # If min-marker solution matched Plan 2, push Plan 3 to a distinct low-marker alternative via no-good cuts
    if sol3 is None:
        for bound_mult in (1.05, 1.15, None):
            max_f = f_opt * bound_mult if bound_mult is not None else None
            cand = _solve_milp_instance(
                sizes,
                ord_vec,
                valid_vecs,
                valid_lengths,
                cost_p=tiny_fab_weight,
                cost_y=ones_y,
                max_fabric=max_f,
                excluded_marker_sets=used_sups,
            )
            if cand is not None and tuple(cand[0]) not in used_sigs:
                sol3 = cand
                break

    # If Plan 2 was still None (ultra-tiny order), fallback to sol3 or sol1
    if sol2 is None:
        sol2 = sol3 or sol1
    if sol3 is None:
        sol3 = sol2

    raw_plans = [
        (
            "pure_efficiency",
            "Phương án 1 — Thuần tối ưu hiệu suất vải",
            "Tối thiểu hóa tuyệt đối tổng lượng vải sử dụng cho toàn đơn hàng.",
            sol1,
        ),
        (
            "balanced",
            "Phương án 2 — Cân bằng hiệu suất & số sơ đồ",
            "Giảm số lượng sơ đồ phải lập trong khi giữ hiệu suất vải sát mức tối ưu.",
            sol2,
        ),
        (
            "min_markers",
            "Phương án 3 — Tối ưu ít sơ đồ nhất",
            "Tối thiểu hóa số sơ đồ & thao tác trải cắt mà hiệu suất vải vẫn tốt.",
            sol3,
        ),
    ]

    # ------------------------------------------------------------------
    # PHASE C: Deep Polish on Unique Winning Markers
    # ------------------------------------------------------------------
    winning_rts: list[tuple[tuple[str, int], ...]] = []
    for _, _, _, (plies, _, _) in raw_plans:
        for k, p in enumerate(plies):
            if p > 0 and valid_rt_list[k] not in winning_rts:
                winning_rts.append(valid_rt_list[k])

    # Check if any large winning marker (>= 6 sets) can also benefit from `--stitch` Seam-Zipping
    # using two already-solved smaller markers in `fast_results` (e.g. 4+4=8 or 7+7=14)!
    stitch_map: dict[tuple[tuple[str, int], ...], list[list[dict[str, Any]]]] = {}
    cached_rts = list(fast_results.keys())
    for rt in winning_rts:
        tot_s = sum(c for _, c in rt)
        if tot_s < 6:
            continue
        r_dict = dict(rt)
        best_pair = None
        best_pair_eff = -1.0
        for a_rt in cached_rts:
            a_s = sum(c for _, c in a_rt)
            if a_s < 2 or a_s >= tot_s:
                continue
            a_d = dict(a_rt)
            rem = {s: r_dict.get(s, 0) - a_d.get(s, 0) for s in set(r_dict) | set(a_d)}
            if any(v < 0 for v in rem.values()):
                continue
            b_rt = ratio_to_tuple(rem)
            if b_rt in fast_results:
                eff = 0.5 * (float(fast_results[a_rt]["efficiency_pct"]) + float(fast_results[b_rt]["efficiency_pct"]))
                if eff > best_pair_eff:
                    best_pair_eff = eff
                    best_pair = (a_rt, b_rt)
        if best_pair is not None:
            stitch_map[rt] = [fast_results[best_pair[0]]["placements"], fast_results[best_pair[1]]["placements"]]

    _emit(
        "phase_c",
        72,
        f"Đang tinh chỉnh sâu (Polish + LP2) {len(winning_rts)} sơ đồ thắng cuộc bằng finals-nest...",
    )
    polished_map = nest_markers_batch(
        inp=inp,
        ratios=[dict(rt) for rt in winning_rts],
        direction_mode=direction_mode,
        quality="polish",
        time_limit_sec=polish_time_sec,
        max_table_length=max_table_length,
        threads_per_job=min(4, max(1, get_cpu_count() // max(1, min(len(winning_rts), 4)))),
        pool_threads=min(len(winning_rts), max(1, get_cpu_count() // 2)),
        piece_angles=piece_angles,
        stitch_map=stitch_map or None,
    )

    # Keep strictly better valid layout between fast & polish (and merge into full pool for post-polish MILP!)
    best_nested: dict[tuple[tuple[str, int], ...], dict[str, Any]] = dict(fast_results)
    for rt in winning_rts:
        fast_m = fast_results[rt]
        pol_m = polished_map.get(rt)
        chosen = fast_m
        if pol_m is not None:
            pol_L = float(pol_m["length_mm"])
            fast_L = float(fast_m["length_mm"])
            within_limit = max_table_length is None or pol_L <= max_table_length + EPS
            if within_limit and pol_L <= fast_L:
                chosen = pol_m
        best_nested[rt] = chosen

    # Post-polish 5ms HiGHS MILP re-optimization: shift plies toward whichever markers compressed deepest in Phase C!
    updated_lengths = [float(best_nested[rt]["length_mm"]) for rt in valid_rt_list]
    L_upd = np.array(updated_lengths, dtype=np.float64)
    re_sol = _solve_milp_instance(
        sizes,
        ord_vec,
        valid_vecs,
        updated_lengths,
        cost_p=L_upd,
        cost_y=1e-2 * ones_y,
    )
    if re_sol is not None:
        re_plies, re_fab, re_m = re_sol
        # Only adopt if all used markers are already in best_nested (always true since best_nested >= fast_results)
        # and total fabric strictly beats all pre-polish plans
        prev_best_fab = min(
            sum(float(best_nested[valid_rt_list[k]]["length_mm"]) * p for k, p in enumerate(plies) if p > 0)
            for _, _, _, (plies, _, _) in raw_plans
        )
        if re_fab < prev_best_fab - 1.0:
            raw_plans[0] = (
                raw_plans[0][0],
                raw_plans[0][1],
                raw_plans[0][2],
                (re_plies, re_fab, re_m),
            )

    # Fast 5ms post-polish check: ensure Plan 1 reflects the best fabric efficiency among the 3 polished plans
    # (if polish improved a lower-marker plan beyond Plan 1, re-order labels cleanly while keeping distinct plans)
    scored_sols = []
    for plan_key, title, subtitle, (plies, _, _) in raw_plans:
        fab = sum(float(best_nested[valid_rt_list[k]]["length_mm"]) * p for k, p in enumerate(plies) if p > 0)
        n_m = sum(1 for p in plies if p > 0)
        scored_sols.append((fab, n_m, plies))

    # Re-assign polished tuples to the 3 strategy roles in clean Pareto order:
    # Role 1 (pure_efficiency): lowest total fabric; Role 3 (min_markers): fewest markers; Role 2: remaining middle plan
    by_fab = sorted(range(len(scored_sols)), key=lambda i: (scored_sols[i][0], scored_sols[i][1]))
    idx_pure = by_fab[0]
    rem_idxs = [i for i in range(len(scored_sols)) if i != idx_pure]
    rem_idxs.sort(key=lambda i: (scored_sols[i][1], scored_sols[i][0]))
    idx_min_m = rem_idxs[0]
    idx_bal = rem_idxs[1] if len(rem_idxs) > 1 else idx_min_m

    raw_plans = [
        (
            "pure_efficiency",
            "Phương án 1 — Thuần tối ưu hiệu suất vải",
            "Tối thiểu hóa tuyệt đối tổng lượng vải sử dụng cho toàn đơn hàng.",
            (scored_sols[idx_pure][2], scored_sols[idx_pure][0], scored_sols[idx_pure][1]),
        ),
        (
            "balanced",
            "Phương án 2 — Cân bằng hiệu suất & số sơ đồ",
            "Cân đối giữa số lượng sơ đồ phải lập và hiệu suất sử dụng vải.",
            (scored_sols[idx_bal][2], scored_sols[idx_bal][0], scored_sols[idx_bal][1]),
        ),
        (
            "min_markers",
            "Phương án 3 — Tối ưu ít sơ đồ nhất",
            "Tối thiểu hóa số sơ đồ & thao tác trải cắt trong khi giữ hiệu suất tốt.",
            (scored_sols[idx_min_m][2], scored_sols[idx_min_m][0], scored_sols[idx_min_m][1]),
        ),
    ]

    # Determine auto-proposed max_plies_per_spread when user omitted it
    all_plan_max_plies = [
        max((p for p in plies if p > 0), default=1)
        for _, _, _, (plies, _, _) in raw_plans
    ]
    plan1_max_ply = all_plan_max_plies[0]
    auto_spread_cap: int | None
    if max_plies_per_spread is not None:
        auto_spread_cap = int(max_plies_per_spread)
    else:
        # Clean factory proposal: keep 1 spread if <= 120 plies, else cap cleanly at 100 plies/spread
        auto_spread_cap = plan1_max_ply if plan1_max_ply <= 120 else 100

    # Assemble & strictly validate all 3 plans
    _emit("phase_c", 92, "Đang chạy bộ kiểm tra chuẩn (Validator eps = 0.01 mm) & tính 8 chỉ số...")
    elapsed_sec = time.perf_counter() - t_start

    plans_out: list[dict[str, Any]] = []
    for plan_key, title, subtitle, (plies, _, _) in raw_plans:
        plies_pairs = [(valid_rt_list[k], int(p)) for k, p in enumerate(plies) if p > 0]
        official_json, ui_placements = _build_plan_output_json(
            plies_pairs, best_nested, auto_spread_cap
        )
        val = validate_cutting_plan(
            inp=inp,
            out=official_json,
            direction_mode=direction_mode,
            max_plies_per_spread=max_plies_per_spread,
            max_sets_per_marker=max_sets_per_marker,
            max_table_length=max_table_length,
            runtime_seconds=elapsed_sec,
            piece_angles=piece_angles,
        )
        plans_out.append(
            {
                "plan_id": plan_key,
                "title": title,
                "subtitle": subtitle,
                "recommended": False,
                "valid": val["valid"],
                "errors": val["errors"],
                "error_count": val["error_count"],
                "metrics": val["metrics"],
                "marker_details": val["marker_details"],
                "order_check": val["order_check"],
                "official_output": official_json,
                "ui_placements": ui_placements,
            }
        )

    # Auto-select & highlight the valid plan with the HIGHEST overall fabric efficiency
    # (within 1 cm = 0.01 m total fabric tie -> prefer fewest independent spreads, then fewest markers!)
    valid_idxs = [i for i in range(len(plans_out)) if plans_out[i]["valid"]]
    if valid_idxs:
        min_fab = min(plans_out[i]["metrics"]["total_fabric_m"] for i in valid_idxs)
        best_idx = max(
            valid_idxs,
            key=lambda i: (
                1 if abs(plans_out[i]["metrics"]["total_fabric_m"] - min_fab) <= 0.01 else 0,
                -plans_out[i]["metrics"]["num_spreads"] if abs(plans_out[i]["metrics"]["total_fabric_m"] - min_fab) <= 0.01 else 0,
                plans_out[i]["metrics"]["overall_efficiency_pct"],
                -plans_out[i]["metrics"]["num_spreads"],
                -plans_out[i]["metrics"]["num_markers"],
            ),
        )
    else:
        best_idx = 0
    plans_out[best_idx]["recommended"] = True
    best_plan = plans_out[best_idx]

    # Compute explicit Auto-Proposed vs User-Specified Limits for UI display
    best_max_sets = max((m["total_sets"] for m in best_plan["marker_details"]), default=1)
    best_max_len_mm = max((m["length_mm"] for m in best_plan["marker_details"]), default=0.0)
    proposed_table_len = int(math.ceil(best_max_len_mm / 100.0) * 100)
    best_max_spread = max(
        (sp for m in best_plan["marker_details"] for sp in m["spreads"]),
        default=1,
    )

    proposed_limits = {
        "max_plies_per_spread": {
            "user_specified": max_plies_per_spread is not None,
            "value": int(max_plies_per_spread) if max_plies_per_spread is not None else int(best_max_spread),
            "proposed_value": int(best_max_spread),
        },
        "max_sets_per_marker": {
            "user_specified": max_sets_per_marker is not None,
            "value": int(max_sets_per_marker) if max_sets_per_marker is not None else int(best_max_sets),
            "proposed_value": int(best_max_sets),
        },
        "max_table_length": {
            "user_specified": max_table_length is not None,
            "value": float(max_table_length) if max_table_length is not None else float(proposed_table_len),
            "proposed_value": float(proposed_table_len),
        },
    }

    _emit("done", 100, f"Hoàn tất 3 phương án trong {elapsed_sec:.2f}s!")

    return {
        "direction_mode": direction_mode,
        "input_summary": summarize_input(inp),
        "applied_constraints": {
            "max_plies_per_spread": max_plies_per_spread,
            "max_sets_per_marker": max_sets_per_marker,
            "max_table_length": max_table_length,
        },
        "proposed_limits": proposed_limits,
        "candidates_evaluated": len(cand_ratios),
        "candidates_valid": len(valid_rt_list),
        "recommended_plan_id": best_plan["plan_id"],
        "runtime_seconds": round(elapsed_sec, 3),
        "runtime_minutes": round(elapsed_sec / 60.0, 4),
        "plans": plans_out,
    }


def suggest_single_marker_ratio(
    inp: dict[str, Any],
    max_sets_per_marker: int | None = None,
    max_table_length: float | None = None,
) -> dict[str, int]:
    """Secondary Feature (1.3 Mode B): Auto-suggest an optimal single-marker size ratio."""
    W = float(inp["W"])
    order_raw = {str(s): int(q) for s, q in inp["order"].items() if int(q) > 0}
    sizes = sort_sizes(list(order_raw.keys()))
    ord_vec = [order_raw[s] for s in sizes]
    total_order = sum(ord_vec)
    size_areas = _compute_size_areas(inp)

    # Pick ideal set count m
    avg_area = sum(order_raw[s] * size_areas[s] for s in sizes) / max(1, total_order)
    if max_table_length is not None:
        m_by_len = max(1, int((max_table_length * W * 0.80) / max(avg_area, 1.0)))
    else:
        m_by_len = 6 if len(sizes) >= 2 else 4

    cap = min(max_sets_per_marker or 8, m_by_len, total_order)
    cap = max(1, cap)
    vec = _largest_remainder_round([float(x) for x in ord_vec], cap, ord_vec)
    if sum(vec) == 0:
        vec[0] = 1
    return {sizes[i]: vec[i] for i in range(len(sizes)) if vec[i] > 0}


def run_single_marker(
    inp: dict[str, Any],
    mode: str = "user_input",  # "user_input" | "auto_suggest"
    ratio: dict[str, int] | None = None,
    direction_mode: str = "free_180",
    max_sets_per_marker: int | None = None,
    max_table_length: float | None = None,
    time_limit_sec: float = 2.5,
    piece_angles: dict[str, int] | None = None,
) -> dict[str, Any]:
    """Secondary Feature (Section 1.3): Single-Marker Nesting by User or Suggested Ratio."""
    t0 = time.perf_counter()
    schema_errs = validate_input_schema(inp)
    if schema_errs:
        raise ValueError("File đầu vào không hợp lệ: " + "; ".join(schema_errs))

    available_sizes = set(str(p["size"]) for p in inp["pieces"])

    if mode == "auto_suggest":
        chosen_ratio = suggest_single_marker_ratio(
            inp,
            max_sets_per_marker=max_sets_per_marker,
            max_table_length=max_table_length,
        )
    else:
        if not ratio:
            raise ValueError("Vui lòng nhập số bộ cho ít nhất 1 cỡ.")
        chosen_ratio = {}
        for s, c in ratio.items():
            ci = int(c)
            if ci > 0:
                if s not in available_sizes:
                    raise ValueError(f"Cỡ '{s}' không có trong file rập.")
                chosen_ratio[s] = ci
        if not chosen_ratio:
            raise ValueError("Tổng số bộ trên sơ đồ phải >= 1.")
        if max_sets_per_marker is not None and sum(chosen_ratio.values()) > max_sets_per_marker:
            raise ValueError(
                f"Tổng số bộ ({sum(chosen_ratio.values())}) vượt giới hạn {max_sets_per_marker} bộ/sơ đồ."
            )

    # Nest; in auto_suggest mode, scale down gracefully if max_table_length is exceeded
    res = nest_single_marker(
        inp=inp,
        ratio=chosen_ratio,
        direction_mode=direction_mode,
        quality="polish",
        time_limit_sec=time_limit_sec,
        max_table_length=max_table_length,
        threads=min(4, get_cpu_count()),
        piece_angles=piece_angles,
    )

    if mode == "auto_suggest" and max_table_length is not None:
        while res["length_mm"] > max_table_length + EPS and sum(chosen_ratio.values()) > 1:
            next_sets = sum(chosen_ratio.values()) - 1
            chosen_ratio = suggest_single_marker_ratio(
                inp,
                max_sets_per_marker=next_sets,
                max_table_length=None,
            )
            res = nest_single_marker(
                inp=inp,
                ratio=chosen_ratio,
                direction_mode=direction_mode,
                quality="polish",
                time_limit_sec=time_limit_sec,
                max_table_length=max_table_length,
                threads=min(4, get_cpu_count()),
                piece_angles=piece_angles,
            )

    official_placements = [
        {
            "marker_id": 1,
            "set_id": int(pl["set_id"]),
            "size": str(pl["size"]),
            "piece_id": str(pl["piece_id"]),
            "vertices": pl["vertices"],
        }
        for pl in res["placements"]
    ]
    ui_placements = [
        {
            **official_placements[i],
            "angle_deg": int(res["placements"][i].get("angle_deg", 0)),
            "locked": False,
        }
        for i in range(len(official_placements))
    ]
    val = validate_marker_placements(
        inp=inp,
        placements=official_placements,
        direction_mode=direction_mode,
        max_table_length=max_table_length,
        max_sets_per_marker=max_sets_per_marker,
        expected_marker_id=1,
        piece_angles=piece_angles,
    )
    elapsed = time.perf_counter() - t0
    return {
        "mode": mode,
        "direction_mode": direction_mode,
        "ratio": chosen_ratio,
        "total_sets": sum(chosen_ratio.values()),
        "length_mm": round(val["marker_length_mm"], 3),
        "length_m": round(val["marker_length_m"], 4),
        "efficiency_pct": round(val["efficiency_pct"], 2),
        "pieces_area_mm2": round(val["pieces_area_mm2"], 2),
        "elapsed_sec": round(elapsed, 3),
        "validation": val,
        "official_output": {
            "markers": [{"marker_id": 1, "spreads": [1]}],
            "placements": official_placements,
        },
        "ui_placements": ui_placements,
    }
