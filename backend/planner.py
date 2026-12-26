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
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from functools import reduce
import json
from typing import Any, Callable

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linprog, milp

from backend.spade_engine import (
    FINALS_NEST_BIN,
    compute_pattern_hash,
    get_cached_marker,
    get_cluster_workers,
    get_cpu_count,
    get_orchestrator_client,
    nest_markers_batch,
    nest_one_marker_direct,
    nest_single_marker,
    ratio_to_tuple,
)
from executor import HttpClusterExecutor, LocalExecutor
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
    max_pool_size: int = 64,
    max_pieces_cap: int = 128,
) -> list[dict[str, int]]:
    """Phase A: Build an exhaustive short-mix + compact-backbone candidate pool.

    For multi-size orders (D >= 2), prioritizes ALL valid 1..3-set mixes (capturing every
    asymmetric cross-fabric Y-width fit such as 2S+XL, L+2M, 2L+S) plus (1,...,1) and a few
    compact order-aligned backbones for Minimal-Marker plans. Larger 4..6-set mixes are then
    discovered dynamically via LP Dual Shadow-Price Column Generation + `--stitch`!
    """
    W = float(inp["W"])
    order_raw = {str(s): int(q) for s, q in inp["order"].items() if int(q) > 0}
    sizes = sort_sizes(list(order_raw.keys()))
    D = len(sizes)
    ord_vec = [order_raw[s] for s in sizes]
    total_order = sum(ord_vec)
    size_areas = _compute_size_areas(inp)
    area_vec = [size_areas[s] for s in sizes]
    pcs_per_size_map: dict[str, int] = defaultdict(int)
    for p in inp["pieces"]:
        sz = str(p["size"])
        if sz in order_raw:
            pcs_per_size_map[sz] += int(p["quantity"])
    pcs_vec = [pcs_per_size_map[s] for s in sizes]

    cap_sets = max(1, min(int(effective_max_sets), total_order))

    def _est_len(vec: tuple[int, ...]) -> float:
        a = sum(vec[i] * area_vec[i] for i in range(D))
        return a / (0.80 * W) if W > 0 else float("inf")

    def _n_pcs(vec: tuple[int, ...]) -> int:
        return sum(vec[i] * pcs_vec[i] for i in range(D))

    def _valid_vec(vec: tuple[int, ...], allow_borderline: bool = True, check_pieces: bool = True) -> bool:
        s = sum(vec)
        if s < 1 or s > cap_sets:
            return False
        for i in range(D):
            if vec[i] < 0 or vec[i] > ord_vec[i]:
                return False
        if check_pieces and s > 1 and _n_pcs(vec) > max_pieces_cap:
            return False
        if max_table_length is not None and s > 1:
            margin = 1.15 if allow_borderline else 1.02
            if _est_len(vec) > max_table_length * margin:
                return False
        return True

    tier1: list[tuple[int, ...]] = []  # Guaranteed feasibility (1-set) + ALL 2..3-set short mixes
    tier2: list[tuple[int, ...]] = []  # (1,...,1) + compact order-aligned backbones (for Plan 3)
    tier3: list[tuple[int, ...]] = []  # Extra residual / 0-1 fallbacks if pool has room

    # Always include all 1-set mixes first (guaranteed exact-order feasibility!)
    for i in range(D):
        tier1.append(tuple(1 if j == i else 0 for j in range(D)))

    if D == 1:
        # Single-size orders (e.g., dev3-105-pcs): prioritize exact divisors (15, 21, 7, 5...) first!
        q = ord_vec[0]
        for d in sorted(range(1, min(q, cap_sets) + 1), reverse=True):
            if q % d == 0 and _valid_vec((d,)):
                tier1.append((d,))
        for m in range(min(cap_sets, q), 0, -1):
            if _valid_vec((m,)):
                tier2.append((m,))
    else:
        # Exhaustive 2-set mixes + 3-set mixes ONLY for D <= 4 (for D >= 5, warmup 1..2-set mixes
        # in 1 fast wave so LP Dual Shadow Pricing immediately focuses on winning 3..6-set mixes
        # instead of starving Stage 1 budget on 55+ warmup jobs — matches Bao's 9c710cf insight!)
        short_max = min(cap_sets, 3 if D <= 4 else 2)
        for total_m in range(2, short_max + 1):
            for comb in itertools.combinations_with_replacement(range(D), total_m):
                v_list = [0] * D
                for idx in comb:
                    v_list[idx] += 1
                v = tuple(v_list)
                if _valid_vec(v):
                    tier1.append(v)

        # All-ones mix (1, 1, ..., 1) if D >= 4
        if D >= 4:
            all_ones = tuple(1 for _ in range(D))
            if _valid_vec(all_ones):
                tier2.append(all_ones)

        # Compact order-aligned backbones + GCD (helps Plan 3 Minimal Markers find 2-3 marker plans)
        g = _gcd_list(ord_vec)
        gcd_vec = tuple(v // g for v in ord_vec)
        if _valid_vec(gcd_vec):
            tier2.append(gcd_vec)

        avg_pcs = sum(pcs_vec[i] * ord_vec[i] for i in range(D)) / max(1, total_order)
        bb_hi = min(cap_sets, max(4, int(max_pieces_cap // max(1.0, avg_pcs))))
        seen_bb: list[tuple[int, ...]] = []
        for m in range(bb_hi, 3, -1):
            lr = tuple(_largest_remainder_round([float(x) for x in ord_vec], m, ord_vec))
            if _valid_vec(lr) and lr not in seen_bb:
                tier2.append(lr)
                seen_bb.append(lr)
            if len(seen_bb) >= 3:
                break

        # Residual peeling from top 2 compact backbones
        for bb in seen_bb[:2]:
            max_plies = min(ord_vec[i] // bb[i] for i in range(D) if bb[i] > 0)
            if max_plies >= 1:
                rem = [ord_vec[i] - max_plies * bb[i] for i in range(D)]
                tot_rem = sum(rem)
                if tot_rem > 0:
                    gr = _gcd_list(rem)
                    rem_gcd = tuple(r // gr for r in rem)
                    if _valid_vec(rem_gcd):
                        tier3.append(rem_gcd)
                    rv = tuple(_largest_remainder_round([float(r) for r in rem], min(bb_hi, tot_rem), rem))
                    if _valid_vec(rv):
                        tier3.append(rv)

    final_vecs: list[tuple[int, ...]] = []
    seen: set[tuple[int, ...]] = set()
    for tier in (tier1, tier2, tier3):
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
    time_limit: float = 3.0,
    mip_rel_gap: float = 1e-5,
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
        options={"time_limit": float(time_limit), "mip_rel_gap": float(mip_rel_gap)},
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
    seed_base: int | None = None,
    continue_search: bool = False,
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
    # PHASE A + B1: Barrier-Free Async Event-Driven LP-Pricing Engine
    # (Short-Mix 1..3 Sets + Continuous Dual Shadow-Price Column Generation
    #  for 4..6 Set --stitch Discovery & Progressive Warm/Fresh Re-Runs)
    # ------------------------------------------------------------------
    max_pieces_cap = 128
    D = len(sizes)
    area_vec = [size_areas[s] for s in sizes]
    pcs_vec = [pcs_per_size[s] for s in sizes]

    _emit("phase_a", 10, "Đang sinh tập phối cỡ ngắn (1–3 bộ) & khởi động vòng định giá LP bất đồng bộ...")
    cand_ratios = generate_candidate_ratios(
        inp=inp,
        effective_max_sets=effective_max_sets,
        max_table_length=max_table_length,
        max_pool_size=64,
        max_pieces_cap=max_pieces_cap,
    )

    def _ratio_pieces(rt: tuple[tuple[str, int], ...]) -> int:
        return sum(pcs_per_size[s] * c for s, c in rt)

    has_odd_qty_size = {
        s: any(int(p["quantity"]) % 2 != 0 for p in inp["pieces"] if str(p["size"]) == s)
        for s in sizes
    }
    if direction_mode == "per_set_one_way":
        has_odd_qty_size = {s: True for s in sizes}
    odd_qty_vec = [has_odd_qty_size[s] for s in sizes]
    # per_set_one_way: whole sets of one size are paired (0 with 180), so every set count must be even
    sym_allowed_glob = direction_mode in ("free_180", "per_set_one_way") and (not piece_angles)

    def _is_sym_even_vec(v: tuple[int, ...]) -> bool:
        return sym_allowed_glob and all((v[i] % 2 == 0) or (not odd_qty_vec[i]) for i in range(D))

    def _is_sym_even_rt(rt: tuple[tuple[str, int], ...]) -> bool:
        return sym_allowed_glob and all((c % 2 == 0) or (not has_odd_qty_size[s]) for s, c in rt)

    # Build extended candidate universe strictly respecting constraints & max_pieces_cap:
    # - D == 1: all 1..effective_max_sets (up to 128 pcs, or 180 pcs for even symmetric sets!)
    # - D <= 5: full 1..6-set combinations (plus 6..8-set even symmetric mixes <= 180 pcs in free_180!)
    # - D >= 6: full 1..4-set combinations + pairwise sums of init_rts up to 6 sets (or 8 for even sym!)
    max_pieces_sym_cap = 180
    universe_vecs: list[tuple[int, ...]] = []
    seen_u: set[tuple[int, ...]] = set()
    if D == 1:
        for m_tot in range(1, effective_max_sets + 1):
            v = (m_tot,)
            if m_tot > ord_vec[0]:
                continue
            cap_p = max_pieces_sym_cap if _is_sym_even_vec(v) else max_pieces_cap
            if m_tot > 1 and m_tot * pcs_vec[0] > cap_p:
                continue
            if max_table_length is not None and m_tot > 1:
                if (m_tot * area_vec[0]) / (0.80 * W) > max_table_length * 1.12:
                    continue
            seen_u.add(v)
            universe_vecs.append(v)
    else:
        enum_max_sets = min(effective_max_sets, 6 if D <= 5 else 4)
        for m_tot in range(1, enum_max_sets + 1):
            for comb in itertools.combinations_with_replacement(range(D), m_tot):
                vl = [0] * D
                for idx in comb:
                    vl[idx] += 1
                v = tuple(vl)
                if any(v[i] > ord_vec[i] for i in range(D)):
                    continue
                cap_p = max_pieces_sym_cap if _is_sym_even_vec(v) else max_pieces_cap
                if m_tot > 1 and sum(v[i] * pcs_vec[i] for i in range(D)) > cap_p:
                    continue
                if max_table_length is not None and m_tot > 1:
                    if sum(v[i] * area_vec[i] for i in range(D)) / (0.80 * W) > max_table_length * 1.12:
                        continue
                if v not in seen_u:
                    seen_u.add(v)
                    universe_vecs.append(v)
        # In free_180 without piece_angles, also include 8-set even symmetric mixes (N/2 <= 90 pairs!)
        if sym_allowed_glob and D <= 5 and effective_max_sets >= 8:
            for comb in itertools.combinations_with_replacement(range(D), 4):
                vl = [0] * D
                for idx in comb:
                    vl[idx] += 2
                v = tuple(vl)
                if v in seen_u or any(v[i] > ord_vec[i] for i in range(D)):
                    continue
                if sum(v[i] * pcs_vec[i] for i in range(D)) > max_pieces_sym_cap:
                    continue
                if max_table_length is not None:
                    if sum(v[i] * area_vec[i] for i in range(D)) / (0.80 * W) > max_table_length * 1.12:
                        continue
                seen_u.add(v)
                universe_vecs.append(v)
    # Also ensure every initial candidate (e.g. compact order backbones) is inside universe_vecs
    init_rts: list[tuple[tuple[str, int], ...]] = []
    for r in cand_ratios:
        rt = ratio_to_tuple(r)
        if not rt or rt in init_rts:
            continue
        init_rts.append(rt)
        v = tuple(dict(rt).get(s, 0) for s in sizes)
        if v not in seen_u:
            seen_u.add(v)
            universe_vecs.append(v)
    if D >= 6:
        base_vecs = [tuple(dict(rt).get(s, 0) for s in sizes) for rt in init_rts]
        lp_max_sets = min(effective_max_sets, 6)
        for i in range(len(base_vecs)):
            for j in range(i, len(base_vecs)):
                v = tuple(base_vecs[i][k] + base_vecs[j][k] for k in range(D))
                if v in seen_u or sum(v) > lp_max_sets:
                    continue
                if any(v[k] > ord_vec[k] for k in range(D)):
                    continue
                if sum(v[k] * pcs_vec[k] for k in range(D)) > max_pieces_cap:
                    continue
                if max_table_length is not None and sum(v) > 1:
                    if sum(v[k] * area_vec[k] for k in range(D)) / (0.80 * W) > max_table_length * 1.12:
                        continue
                seen_u.add(v)
                universe_vecs.append(v)

    vec_to_rt_all = {
        v: tuple((sizes[i], v[i]) for i in range(D) if v[i] > 0)
        for v in universe_vecs
    }

    pattern_hash = compute_pattern_hash(inp)
    inp_str = json.dumps(inp, separators=(",", ":"))
    cpu = get_cpu_count()
    orch_client = get_orchestrator_client()
    cluster_ex: HttpClusterExecutor | None = None
    if orch_client is not None:
        total_slots = max(1, orch_client.total_threads())
    else:
        worker_urls = get_cluster_workers()
        total_slots = cpu
        if worker_urls:
            local_ex = LocalExecutor(bin_path=str(FINALS_NEST_BIN), max_concurrent=cpu, threads_per_job=1)
            cluster_ex = HttpClusterExecutor(worker_urls, local_fallback=local_ex, include_local=True)
            remote_slots = sum(cluster_ex._cap.values())
            total_slots = max(cpu, cpu + remote_slots)

    pool_best: dict[tuple[tuple[str, int], ...], dict[str, Any]] = {}
    runs_count: dict[tuple[tuple[str, int], ...], int] = {}

    # Hydrate cache hits across universe (instant re-planning when only max_plies/constraints change!)
    init_queue: list[tuple[tuple[str, int], ...]] = []
    cached_init_hits = 0
    for rt in init_rts:
        hit = get_cached_marker(inp, pattern_hash, dict(rt), direction_mode=direction_mode, piece_angles=piece_angles)
        if hit is not None:
            pool_best[rt] = hit
            runs_count[rt] = 1
            cached_init_hits += 1
        else:
            init_queue.append(rt)

    # Also hydrate any cached 4..6 set mixes already discovered in prior runs
    for v, rt in vec_to_rt_all.items():
        if rt not in pool_best:
            hit = get_cached_marker(inp, pattern_hash, dict(rt), direction_mode=direction_mode, piece_angles=piece_angles)
            if hit is not None:
                pool_best[rt] = hit
                runs_count[rt] = 1

    # Dynamic seed_base prevents repeated/distributed runs from replaying identical trajectories
    seed_eff = int(seed_base) if seed_base is not None else (int(time.time() * 1000) % 100000)

    # Compute barrier-free Stage 1 wall-clock budget:
    # - Fast unit tests (fast<0.5, polish<1.2): only run uncached init_queue (~0.5s)
    # - Cached pool with enough LP-discovered mixes & continue_search=False: instant MILP re-plan
    # - Otherwise: run barrier-free async LP-pricing loop from cached/fresh pool!
    all_cached = len(init_queue) == 0 and cached_init_hits == len(init_rts)
    pool_already_rich = all_cached and (len(pool_best) >= len(init_rts) + (0 if D == 1 else 8))
    enable_lp_loop = (
        (continue_search or not pool_already_rich)
        and effective_max_sets >= 2
        and not (fast_time_sec < 0.5 and polish_time_sec < 1.2)
    )
    init_wave_est = (len(init_queue) / max(1, total_slots)) * max(0.35, float(fast_time_sec))
    if enable_lp_loop:
        if total_slots >= 12 and float(polish_time_sec) >= 2.0:
            # Give multi-node clusters full ~24s of LP+Sym180 discovery (keeps total case ~45-50s
            # instead of terminating early at 27s when fast 1-2 set warmup completes in 1s!)
            extra_lp_sec = max(24.0, float(polish_time_sec) * 8.0)
        else:
            extra_lp_sec = float(polish_time_sec) * 1.95
    else:
        extra_lp_sec = 0.0
    explore_budget = max(init_wave_est * 1.15, init_wave_est + extra_lp_sec)
    base_t = (
        min(4.5, max(float(fast_time_sec) * 0.75, 0.32 * explore_budget * total_slots / max(1, len(init_queue))))
        if enable_lp_loop
        else float(fast_time_sec)
    )

    if init_queue or enable_lp_loop:
        _emit(
            "phase_a",
            20,
            f"Đang chạy vòng khám phá phối cỡ & định giá LP bất đồng bộ ({total_slots} luồng)...",
        )
        t_stage1 = time.perf_counter()

        def _stage1_left() -> float:
            return explore_budget - (time.perf_counter() - t_stage1)

        busy_rts: set[tuple[tuple[str, int], ...]] = set()
        deep_runs: dict[tuple[tuple[str, int], ...], int] = {}
        seed_seq = 0
        # Pure fast_fail + balanced diversity (180° symmetry handles head-to-toe interlocking inside free_180!)
        portfolio = ("fast_fail", "fast_fail", "fast_fail", "fast_fail", "fast_fail", "balanced")

        # Pre-sort init_queue shortest-sets first (1-set mixes guarantee immediate LP feasibility!)
        init_queue.sort(key=lambda rt: (sum(c for _, c in rt), rt))
        init_tasks: list[tuple[tuple[tuple[str, int], ...], str]] = [(rt, "fast_fail") for rt in init_queue]

        def _pick_next_async_job() -> tuple[tuple[tuple[str, int], ...], float, list[list[dict[str, Any]]] | None, str, str] | None:
            if init_tasks:
                rt, prof = init_tasks.pop(0)
                n_pcs = _ratio_pieces(rt)
                t_job = max(0.35, base_t * min(1.55, max(0.55, n_pcs / 45.0)))
                sym_m = "on" if _is_sym_even_rt(rt) else "off"
                return rt, t_job, None, prof, sym_m

            if not enable_lp_loop or _stage1_left() < 1.35:
                return None

            done_rts = [
                rt for rt, res in pool_best.items()
                if max_table_length is None or float(res["length_mm"]) <= max_table_length + EPS
            ]
            if not done_rts:
                return None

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

            # Late-Stage Basis Focus ("dồn giờ cuối"): from 52% of Stage 1 budget onward,
            # dedicate remaining compute exclusively to the mixes the LP plan rests on,
            # with Primitive-Shadow Propagation (so a doubled composite k*u never starves u!)
            # and longer mostly-fresh starts to escape early local optima!
            if (time.perf_counter() - t_stage1) > 0.52 * explore_budget:
                rest = [rt for rt in done_rts if rt not in busy_rts]
                if rest:
                    lp_basis_prims: set[tuple[tuple[str, int], ...]] = set()
                    if D > 1 and lp_res.x is not None:
                        for idx_b, x_val in enumerate(lp_res.x):
                            if float(x_val) > 1e-3:
                                b_rt = done_rts[idx_b]
                                lp_basis_prims.add(b_rt)
                                g_b = _gcd_list([c for _, c in b_rt])
                                if g_b > 1:
                                    lp_basis_prims.add(tuple((s, c // g_b) for s, c in b_rt))

                    def _late_score(rt: tuple[tuple[str, int], ...]) -> tuple[float, tuple[tuple[str, int], ...]]:
                        v = tuple(dict(rt).get(s, 0) for s in sizes)
                        w = max(1.0, float(sum(prices[i] * v[i] for i in range(D))))
                        rc = (float(pool_best[rt]["length_mm"]) - w) / w
                        basis_bonus = -0.0035 if rt in lp_basis_prims else 0.0
                        eff_pcs = (_ratio_pieces(rt) // 2) if _is_sym_even_rt(rt) else _ratio_pieces(rt)
                        agility = -0.0018 if eff_pcs <= 85 else 0.0
                        return (rc + basis_bonus + agility + 0.0022 * deep_runs.get(rt, 0), rt)

                    chosen_rt = min(rest, key=_late_score)
                    d_cnt = deep_runs.get(chosen_rt, 0) + 1
                    deep_runs[chosen_rt] = d_cnt
                    n_pcs = _ratio_pieces(chosen_rt)
                    t_raw = max(3.5, 0.16 * explore_budget) * max(0.6, min(1.5, n_pcs / 60.0))
                    t_job = min(_stage1_left() - 0.25, t_raw)
                    if t_job >= 1.1:
                        st_src = [pool_best[chosen_rt]["placements"]] if (d_cnt % 3 == 0) else None
                        prof = portfolio[(d_cnt - 1) % len(portfolio)]
                        sym_m = "mix" if (_is_sym_even_rt(chosen_rt) and st_src is None) else "off"
                        return chosen_rt, t_job, st_src, prof, sym_m

            el_s1 = time.perf_counter() - t_stage1
            in_stage1a = (D > 1 and D <= 4) and (el_s1 < 0.16 * explore_budget)
            best_choice: tuple[float, tuple[tuple[str, int], ...], list[list[dict[str, Any]]] | None, bool] | None = None
            for v in universe_vecs:
                if in_stage1a and sum(v) > 3 and v != (1,) * D:
                    continue
                rt = vec_to_rt_all[v]
                if rt in busy_rts:
                    continue
                worth = float(sum(prices[i] * v[i] for i in range(D)))
                if worth <= 1.0:
                    continue
                n_r = runs_count.get(rt, 0)
                if v in vec_to_done:
                    cur_L = float(pool_best[rt]["length_mm"])
                    hope = 0.020 / ((1 + n_r) ** 0.6)
                    score = (cur_L - worth) / worth - hope
                    # Continue from best layout; fresh start periodically to escape local minima!
                    use_warm = (n_r % 2 == 1) if in_stage1a else (n_r % 3 != 0)
                    stitch_src = [pool_best[rt]["placements"]] if use_warm else None
                    is_new = False
                else:
                    best_ab: tuple[float, tuple[tuple[str, int], ...], tuple[tuple[str, int], ...]] | None = None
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
                    if max_table_length is not None and est_L > max_table_length * 1.06:
                        continue
                    # CRITICAL SYMMETRY UNLOCK: Start untested even mixes FRESH (`stitch_src=None`) with
                    # `--symmetry on` so 180° symmetric search actually fires (+1.06% proven!) instead of
                    # being bypassed by asymmetric `--stitch [A, B]`!
                    is_sym = _is_sym_even_vec(v)
                    hope = 0.017 if is_sym else 0.014
                    score = (est_L - worth) / worth - hope
                    stitch_src = None if is_sym else [pool_best[a_rt]["placements"], pool_best[b_rt]["placements"]]
                    is_new = True

                if best_choice is None or score < best_choice[0]:
                    best_choice = (score, rt, stitch_src, is_new)

            if best_choice is None:
                return None

            _, chosen_rt, stitch_src, is_new = best_choice
            n_r = runs_count.get(chosen_rt, 0)
            n_pcs = _ratio_pieces(chosen_rt)
            is_sym = _is_sym_even_rt(chosen_rt)
            t_raw = max(1.6 if is_sym else 1.4, base_t * (1.5 if (is_sym and is_new) else 1.25)) * max(0.6, min(1.5, n_pcs / 50.0)) * (1.0 + 0.35 * n_r)
            t_job = min(_stage1_left() - 0.25, t_raw)
            if t_job < 1.1:
                return None
            prof = portfolio[n_r % len(portfolio)]
            sym_m = "on" if (is_sym and is_new) else ("mix" if (is_sym and stitch_src is None) else "off")
            return chosen_rt, t_job, stitch_src, prof, sym_m

        active_futs: dict[Any, tuple[tuple[str, int], ...]] = {}
        with ThreadPoolExecutor(max_workers=max(1, total_slots)) as pool:
            while True:
                while len(active_futs) < total_slots:
                    if not init_tasks and (not enable_lp_loop or _stage1_left() <= 1.35):
                        break
                    nxt = _pick_next_async_job()
                    if nxt is None:
                        break
                    rt, t_job, st_blocks, prof, sym_m = nxt
                    seed_seq += 1
                    busy_rts.add(rt)
                    fut = pool.submit(
                        nest_one_marker_direct,
                        inp,
                        inp_str,
                        pattern_hash,
                        dict(rt),
                        direction_mode,
                        t_job,
                        1,
                        seed_eff + 1000 + seed_seq * 17,
                        piece_angles,
                        st_blocks,
                        "fast",
                        True,
                        cluster_ex,
                        orch_client,
                        prof,
                        sym_m,
                    )
                    active_futs[fut] = rt

                if not active_futs:
                    break

                done_set, _ = wait(active_futs.keys(), return_when=FIRST_COMPLETED)
                for fut in done_set:
                    rt = active_futs.pop(fut)
                    busy_rts.discard(rt)
                    runs_count[rt] = runs_count.get(rt, 0) + 1
                    try:
                        res = fut.result()
                    except Exception:
                        res = None
                    if res is not None and (rt not in pool_best or float(res["length_mm"]) < float(pool_best[rt]["length_mm"])):
                        pool_best[rt] = res

    # Filter out candidates exceeding user's max_table_length
    valid_rt_list: list[tuple[tuple[str, int], ...]] = []
    valid_vecs: list[list[int]] = []
    valid_lengths: list[float] = []

    for rt, res in pool_best.items():
        L_mm = float(res["length_mm"])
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
            single_L = pool_best.get(single_rt, {}).get("length_mm", 0.0)
            raise ValueError(
                f"Không thể lập kế hoạch với chiều dài bàn cắt {max_table_length:g} mm: "
                f"chỉ riêng 1 bộ cỡ {sz} đã dài tối thiểu {single_L:.1f} mm."
            )

    # LP-price pre-MILP filter (`keep=50`): when pool grows large (>50 mixes), retain all 1-set
    # feasibility mixes + top-scoring reduced-cost mixes so HiGHS MILP solves in <0.05s!
    if len(valid_rt_list) > 50:
        lp_filt = linprog(
            np.array(valid_lengths, dtype=np.float64),
            A_eq=np.array(valid_vecs, dtype=np.float64).T,
            b_eq=np.array(ord_vec, dtype=np.float64),
            method="highs",
        )
        if lp_filt.status == 0 and lp_filt.eqlin is not None and lp_filt.eqlin.marginals is not None:
            pr = np.asarray(lp_filt.eqlin.marginals, dtype=np.float64)
            if float(np.sum(pr)) < 0.0:
                pr = -pr
            ratios_lp = [
                valid_lengths[i] / max(float(np.dot(pr, valid_vecs[i])), 1e-9)
                for i in range(len(valid_rt_list))
            ]
            keep_set: list[int] = []
            # 1. Always keep all 1-set mixes (exact-order feasibility guarantee)
            for i in range(len(valid_rt_list)):
                if sum(valid_vecs[i]) == 1:
                    keep_set.append(i)
            # 2. Keep top 4 full-size-coverage mixes (supports Plan 3 Minimal Markers)
            full_idxs = sorted(
                (i for i in range(len(valid_rt_list)) if i not in keep_set and all(x > 0 for x in valid_vecs[i])),
                key=lambda i: ratios_lp[i],
            )
            keep_set.extend(full_idxs[:4])
            # 3. Fill remaining slots up to 50 strictly by best LP reduced-cost ratio!
            seen_k = set(keep_set)
            rest_idxs = sorted(
                (i for i in range(len(valid_rt_list)) if i not in seen_k),
                key=lambda i: ratios_lp[i],
            )
            keep_set.extend(rest_idxs[: max(0, 50 - len(keep_set))])
            valid_rt_list = [valid_rt_list[i] for i in keep_set]
            valid_vecs = [valid_vecs[i] for i in keep_set]
            valid_lengths = [valid_lengths[i] for i in keep_set]

    # ------------------------------------------------------------------
    # PHASE B2: MILP Optimization for 3 Distinct Cutting Plan Strategies
    # ------------------------------------------------------------------
    _emit("phase_b", 58, f"Đang tối ưu MILP (HiGHS) trên {len(valid_rt_list)} sơ đồ hợp lệ...")
    K = len(valid_rt_list)
    L_arr = np.array(valid_lengths, dtype=np.float64)
    ones_y = np.ones(K, dtype=np.float64)

    # Plan 1: Pure Fabric Efficiency (with zero-loss <= 5 mm tie-break to remove redundant marker splits)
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
    if m1 > 1:
        tie_sol = _solve_milp_instance(
            sizes,
            ord_vec,
            valid_vecs,
            valid_lengths,
            cost_p=(1e-5 / max(f_opt, 1.0)) * L_arr,
            cost_y=ones_y,
            max_fabric=f_opt + 5.0,
            time_limit=1.2,
            mip_rel_gap=1e-4,
        )
        if tie_sol is not None and tie_sol[2] < m1:
            sol1 = tie_sol
            plies1, f_opt, m1 = sol1

    sig1 = tuple(plies1)
    sup1 = frozenset(k for k, p in enumerate(plies1) if p > 0)

    # Plan 2: Balanced Efficiency & Marker Count (Pareto clean-up removing 1-ply tails within tiny fabric tol)
    sol2 = None
    tiny_fab_w = (1e-6 / max(f_opt, 1.0)) * L_arr
    for tol in (0.001, 0.003, 0.008, 0.02, 0.045):
        cand = _solve_milp_instance(
            sizes,
            ord_vec,
            valid_vecs,
            valid_lengths,
            cost_p=tiny_fab_w,
            cost_y=ones_y,
            max_fabric=f_opt * (1.0 + tol),
            time_limit=1.2,
            mip_rel_gap=1e-4,
        )
        if cand is not None and tuple(cand[0]) != sig1 and cand[2] < m1:
            sol2 = cand
            break

    if sol2 is None:
        for lam_frac in (0.004, 0.008, 0.015, 0.025, 0.045, 0.08):
            cand = _solve_milp_instance(
                sizes,
                ord_vec,
                valid_vecs,
                valid_lengths,
                cost_p=L_arr,
                cost_y=(lam_frac * f_opt) * ones_y,
                time_limit=1.2,
                mip_rel_gap=1e-4,
            )
            if cand is not None and tuple(cand[0]) != sig1:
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
            time_limit=1.5,
            mip_rel_gap=1e-4,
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
            time_limit=1.5,
            mip_rel_gap=1e-4,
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
            time_limit=1.2,
            mip_rel_gap=1e-4,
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
                time_limit=1.2,
                mip_rel_gap=1e-4,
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
    # PHASE C: Impact-Weighted Hybrid Warm-Start Multi-Thread Polish
    # ------------------------------------------------------------------
    winning_rts: list[tuple[tuple[str, int], ...]] = []
    for _, _, _, (plies, _, _) in raw_plans:
        for k, p in enumerate(plies):
            if p > 0 and valid_rt_list[k] not in winning_rts:
                winning_rts.append(valid_rt_list[k])

    # Compute Plan 1 fabric share so high-ply backbone markers get deep polish while 1-ply tails &
    # secondary-plan-only markers don't starve Plan 1 of wall time or threads!
    plan1_shares: dict[tuple[tuple[str, int], ...], float] = {}
    for k, p in enumerate(plies1):
        if p > 0:
            rt = valid_rt_list[k]
            plan1_shares[rt] = (valid_lengths[k] * p) / max(f_opt, 1.0)

    polish_times: dict[tuple[tuple[str, int], ...], float] = {}
    stitch_map: dict[tuple[tuple[str, int], ...], list[list[dict[str, Any]]]] = {}
    cached_rts = list(pool_best.keys())

    # Sort winning markers highest Plan-1 fabric impact first so critical markers run first
    winning_rts.sort(key=lambda rt: -plan1_shares.get(rt, 0.0))

    for rt in winning_rts:
        share = plan1_shares.get(rt, 0.0)
        if share >= 0.15:
            polish_times[rt] = float(polish_time_sec) * 1.15
        elif share >= 0.05:
            polish_times[rt] = float(polish_time_sec) * 0.85
        else:
            # Tiny <5% tail or Plan 2/3-only marker: quick polish (still >=2T warm+fresh!)
            polish_times[rt] = max(1.2, min(2.5, float(polish_time_sec) * 0.35))

        # Default to 1-block warm-start (even threads warm-start + stitch_floor, odd threads fresh LBF!)
        cur_L = float(pool_best[rt]["length_mm"])
        stitch_src = [pool_best[rt]["placements"]]

        # For large markers (>= 6 sets), check if a strictly cheaper 2-block seam-zip exists
        tot_s = sum(c for _, c in rt)
        if tot_s >= 6:
            r_dict = dict(rt)
            best_pair_L = cur_L
            for a_rt in cached_rts:
                a_s = sum(c for _, c in a_rt)
                if a_s < 2 or a_s >= tot_s:
                    continue
                a_d = dict(a_rt)
                rem = {s: r_dict.get(s, 0) - a_d.get(s, 0) for s in set(r_dict) | set(a_d)}
                if any(v < 0 for v in rem.values()):
                    continue
                b_rt = ratio_to_tuple(rem)
                if b_rt in pool_best:
                    pair_L = float(pool_best[a_rt]["length_mm"]) + float(pool_best[b_rt]["length_mm"])
                    if pair_L < best_pair_L:
                        best_pair_L = pair_L
                        stitch_src = [pool_best[a_rt]["placements"], pool_best[b_rt]["placements"]]
        stitch_map[rt] = stitch_src

    eff_threads = orch_client.total_threads() if orch_client is not None else get_cpu_count()
    eff_threads = max(1, eff_threads)
    n_win = max(1, len(winning_rts))

    # Kaggle scaling breakthrough: when >= 8 cluster/multi-core threads are available and polish_time >= 1.5s,
    # run ONE single parallel wave of long independent `1T` jobs (`~3.2x polish_time_sec`, 8-15s each!)
    # instead of shorter `4T x 3s` jobs — 3x deeper per winning marker in the SAME ~11s wall-clock!
    if eff_threads >= 8 and float(polish_time_sec) >= 1.5 and winning_rts:
        # Allocate 1T slots proportionally to Plan-1 fabric share so all cluster threads run in 1 wave
        slots_per_rt: dict[tuple[tuple[str, int], ...], int] = {}
        used_slots = 0
        for rt in winning_rts:
            sh = plan1_shares.get(rt, 0.0)
            want = 3 if sh >= 0.15 else (2 if sh >= 0.05 else 1)
            slots_per_rt[rt] = want
            used_slots += want
        # Trim down if total exceeds cluster capacity (keeping >= 1 per winning marker)
        if used_slots > eff_threads:
            for rt in reversed(winning_rts):
                while slots_per_rt[rt] > 1 and used_slots > eff_threads:
                    slots_per_rt[rt] -= 1
                    used_slots -= 1
        # Distribute any idle cluster threads to top Plan-1 markers (up to 5 concurrent seeds)
        top_rts = [rt for rt in winning_rts if plan1_shares.get(rt, 0.0) >= 0.06] or winning_rts[:2]
        rr_i = 0
        while used_slots < eff_threads and top_rts:
            rt = top_rts[rr_i % len(top_rts)]
            if slots_per_rt[rt] < 5:
                slots_per_rt[rt] += 1
                used_slots += 1
            elif all(slots_per_rt[x] >= 5 for x in top_rts):
                break
            rr_i += 1

        pol_jobs: list[tuple[tuple[tuple[str, int], ...], float, int, list[list[dict[str, Any]]] | None, str, str]] = []
        j_seq = 0
        for rt in winning_rts:
            sh = plan1_shares.get(rt, 0.0)
            n_seeds = slots_per_rt[rt]
            is_sym = _is_sym_even_rt(rt)
            if sh >= 0.15:
                t_p = min(18.0, max(6.0, float(polish_time_sec) * 4.5))
            elif sh >= 0.05:
                t_p = min(14.0, max(4.5, float(polish_time_sec) * 3.5))
            else:
                t_p = min(7.5, max(2.2, float(polish_time_sec) * 1.8))
            st_base = stitch_map.get(rt)
            for k_s in range(n_seeds):
                j_seq += 1
                # Diversity across parallel 1T seeds:
                # - k_s == 0: Warm-Start from best/2-block stitch (`fast_fail`) -> monotonic floor + breaks symmetry!
                # - k_s == 1: Fresh Start (`fast_fail`, `--symmetry on` if even free_180!)
                # - k_s == 2: Fresh Start (`fast_fail`, `--symmetry on` if even free_180; in per_set_one_way use `all_zero` ONLY if >=3 seeds!)
                # - k_s == 3: Fresh Start (`balanced`, `--symmetry off` to cover rare asymmetric winners!)
                # - k_s >= 4: Warm-Start (`fast_fail`)
                st_k = st_base if (k_s == 0 or k_s >= 4) else None
                if direction_mode == "per_set_one_way" and n_seeds >= 3 and k_s == 2 and st_k is None:
                    prof_k = "all_zero"
                elif k_s == 3:
                    prof_k = "balanced"
                else:
                    prof_k = "fast_fail"
                sym_k = "on" if (is_sym and st_k is None and k_s in (1, 2)) else "off"
                sd_k = seed_eff + 500 + j_seq * 23
                pol_jobs.append((rt, t_p, sd_k, st_k, prof_k, sym_k))

        _emit(
            "phase_c",
            72,
            f"Đang tinh chỉnh sâu 1T×Deep+Sym180 ({len(pol_jobs)} seed song song / {eff_threads}T + NFP180 + LP2) cho {len(winning_rts)} sơ đồ...",
        )
        polished_map: dict[tuple[tuple[str, int], ...], dict[str, Any]] = {}
        with ThreadPoolExecutor(max_workers=max(1, min(len(pol_jobs), eff_threads))) as pol_ex:
            fut_map = {
                pol_ex.submit(
                    nest_one_marker_direct,
                    inp,
                    inp_str,
                    pattern_hash,
                    dict(rt),
                    direction_mode,
                    t_p,
                    1,
                    sd_k,
                    piece_angles,
                    st_k,
                    "polish",
                    True,
                    cluster_ex,
                    orch_client,
                    prof_k,
                    sym_k,
                ): rt
                for rt, t_p, sd_k, st_k, prof_k, sym_k in pol_jobs
            }
            for fut in fut_map:
                rt = fut_map[fut]
                try:
                    res = fut.result()
                except Exception:
                    res = None
                if res is not None:
                    L_r = float(res["length_mm"])
                    within_limit = max_table_length is None or L_r <= max_table_length + EPS
                    if within_limit and (rt not in polished_map or L_r < float(polished_map[rt]["length_mm"])):
                        polished_map[rt] = res
    else:
        if eff_threads >= 4:
            if n_win == 1:
                pol_threads_per_job = min(4, eff_threads)
            elif n_win == 2:
                pol_threads_per_job = min(4, max(2, eff_threads // 2))
            else:
                pol_threads_per_job = min(4, max(2, eff_threads // min(n_win, 3)))
            pol_pool_threads = max(1, eff_threads // pol_threads_per_job)
        else:
            pol_threads_per_job = 1
            pol_pool_threads = max(1, min(n_win, eff_threads))

        _emit(
            "phase_c",
            72,
            f"Đang tinh chỉnh sâu (Hybrid Warm-Start + Fresh {pol_threads_per_job}T + NFP180 + LP2) {len(winning_rts)} sơ đồ...",
        )
        polished_map = nest_markers_batch(
            inp=inp,
            ratios=[dict(rt) for rt in winning_rts],
            direction_mode=direction_mode,
            quality="polish",
            time_limit_sec=polish_time_sec,
            time_limits_map=polish_times,
            max_table_length=max_table_length,
            threads_per_job=pol_threads_per_job,
            pool_threads=pol_pool_threads,
            piece_angles=piece_angles,
            stitch_map=stitch_map or None,
            seed_offset=seed_eff + 500,
        )

    # Keep strictly better valid layout between pool_best & polish (and merge for post-polish MILP!)
    best_nested: dict[tuple[tuple[str, int], ...], dict[str, Any]] = dict(pool_best)
    for rt in winning_rts:
        prev_m = pool_best[rt]
        pol_m = polished_map.get(rt)
        chosen = prev_m
        if pol_m is not None:
            pol_L = float(pol_m["length_mm"])
            prev_L = float(prev_m["length_mm"])
            within_limit = max_table_length is None or pol_L <= max_table_length + EPS
            if within_limit and pol_L <= prev_L:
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
        if re_m > 1:
            re_tie = _solve_milp_instance(
                sizes,
                ord_vec,
                valid_vecs,
                updated_lengths,
                cost_p=(1e-5 / max(re_fab, 1.0)) * L_upd,
                cost_y=ones_y,
                max_fabric=re_fab + 5.0,
                time_limit=1.2,
                mip_rel_gap=1e-4,
            )
            if re_tie is not None and re_tie[2] < re_m:
                re_plies, re_fab, re_m = re_tie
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
        "candidates_evaluated": len(pool_best),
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
