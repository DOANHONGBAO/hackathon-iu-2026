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
import threading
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
        if D <= 5:
            # Exhaustive 2-set mixes + 3-set mixes ONLY for D <= 4 (for D == 5, warmup 1..2-set mixes
            # in 1 fast wave so LP Dual Shadow Pricing immediately focuses on winning 3..6-set mixes!)
            short_max = min(cap_sets, 3 if D <= 4 else 2)
            for total_m in range(2, short_max + 1):
                for comb in itertools.combinations_with_replacement(range(D), total_m):
                    v_list = [0] * D
                    for idx in comb:
                        v_list[idx] += 1
                    v = tuple(v_list)
                    if _valid_vec(v):
                        tier1.append(v)
        else:
            # Many sizes (D >= 6): ensure balanced 2-set coverage across ALL sizes instead of
            # lexicographically truncating to only the first 2-3 sizes!
            if cap_sets >= 2:
                # 1. Same-size doubles (2*e_i)
                for i in range(D):
                    v = tuple(2 if j == i else 0 for j in range(D))
                    if _valid_vec(v):
                        tier1.append(v)
                # 2. Extreme-opposite pairs (small + large interlock nicely!)
                for i in range(D // 2):
                    j = D - 1 - i
                    if j != i:
                        v = tuple(1 if (k == i or k == j) else 0 for k in range(D))
                        if _valid_vec(v):
                            tier1.append(v)
                # 3. Adjacent pairs (i, i+1)
                for i in range(D - 1):
                    v = tuple(1 if (k == i or k == i + 1) else 0 for k in range(D))
                    if _valid_vec(v):
                        tier1.append(v)
                # 4. Remaining 2-set pairs prioritized by largest combined order demand
                all_pairs = []
                for i in range(D):
                    for j in range(i + 1, D):
                        all_pairs.append((-(ord_vec[i] + ord_vec[j]), i, j))
                all_pairs.sort()
                for _, i, j in all_pairs:
                    v = tuple(1 if (k == i or k == j) else 0 for k in range(D))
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

    # Always keep ALL D 1-set mixes so MILP exact-order feasibility is guaranteed for ANY D!
    eff_pool_cap = max(int(max_pool_size), D + min(36, D * 3))
    final_vecs: list[tuple[int, ...]] = []
    seen: set[tuple[int, ...]] = set()
    for tier in (tier1, tier2, tier3):
        for v in tier:
            if v not in seen:
                seen.add(v)
                final_vecs.append(v)
                if len(final_vecs) >= eff_pool_cap and sum(v) > 1:
                    break
        if len(final_vecs) >= eff_pool_cap:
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


def _dress_layout_for_mix(
    layout: list[dict[str, Any]],
    shapes: dict[tuple[str, str], np.ndarray],
    sizes: list[str],
    dst_vec: tuple[int, ...],
    width: float,
) -> list[dict[str, Any]] | None:
    """Size-template borrowing (`dress` from manh_nhat/short_mix.py):
    Convert a dense layout of mix `src` into a warm start for mix `dst` (same total sets):
    every piece is replaced by its counterpart in the target size with same centre & 0°/180° turn;
    residual overlaps are separated by `finals-nest --warm-step 0.01`."""
    old: dict[int, str] = {int(p["set_id"]): str(p["size"]) for p in layout}
    want = [s for s, k in zip(sizes, dst_vec) for _ in range(k)]
    if len(want) != len(old):
        return None
    size_rank = {s: idx for idx, s in enumerate(sizes)}
    new_sz: dict[int, str] = {}
    for sid, sz in sorted(old.items(), key=lambda x: size_rank.get(x[1], 0)):
        if sz in want:
            new_sz[sid] = sz
            want.remove(sz)
    for sid in sorted((i for i in old if i not in new_sz), key=lambda i: size_rank.get(old[i], 0)):
        if not want:
            return None
        new_sz[sid] = want.pop(0)

    old_area = sum(polygon_area_mm2(p["vertices"]) for p in layout)
    if old_area <= 1e-6:
        return None
    try:
        new_area = sum(
            polygon_area_mm2(shapes[(new_sz[int(p["set_id"])], str(p["piece_id"]))].tolist())
            for p in layout
        )
    except KeyError:
        return None
    grow = 1.08 * new_area / old_area
    out: list[dict[str, Any]] = []
    for p in layout:
        sid = int(p["set_id"])
        sz = str(p["size"])
        pid = str(p["piece_id"])
        nsz = new_sz[sid]
        v = np.asarray(p["vertices"], dtype=np.float64)
        o = shapes[(sz, pid)]
        same = float(np.ptp(v - o, axis=0).max()) <= float(np.ptp(v + o, axis=0).max())
        n = shapes[(nsz, pid)] * (1.0 if same else -1.0)
        half = np.ptp(n, axis=0) / 2.0
        mid = (v.min(axis=0) + v.max(axis=0)) / 2.0
        at = np.array(
            [
                max(float(half[0]), float(mid[0]) * grow),
                min(max(float(mid[1]), float(half[1])), width - float(half[1])),
            ],
            dtype=np.float64,
        )
        placed = n - (n.min(axis=0) + n.max(axis=0)) / 2.0 + at
        out.append(
            {
                "set_id": sid,
                "size": nsz,
                "piece_id": pid,
                "vertices": placed.tolist(),
            }
        )
    return out


def run_cut_order_plan(
    inp: dict[str, Any],
    direction_mode: str = "free_180",
    max_plies_per_spread: int | None = None,
    max_sets_per_marker: int | None = None,
    max_table_length: float | None = None,
    fast_time_sec: float = 0.85,
    polish_time_sec: float = 3.0,
    piece_angles: dict[str, int] | None = None,
    min_gap_mm: float = 0.0,
    progress_cb: Callable[[str, int, str], None] | None = None,
    live_cb: Callable[[dict[str, Any]], None] | None = None,
    stop_event: threading.Event | None = None,
    seed_base: int | None = None,
    continue_search: bool = False,
    time_budget_sec: float | None = None,
    use_cache: bool = False,
) -> dict[str, Any]:
    """Execute the `manh_nhat` 3-Phase Cut Order Planning Engine (Short-Mix + Adaptive LP
    Shadow-Pricing + 180° Symmetry for free_180 & per_set_one_way + Size-Template Borrowing
    `dress` + `--warm-step` + 3-Strategy HiGHS MILP) and return 3 validated plans."""
    t_start = time.perf_counter()
    min_gap_mm = max(0.0, float(min_gap_mm or 0.0))

    def _emit(phase: str, pct: int, msg: str) -> None:
        if progress_cb:
            progress_cb(phase, pct, msg)

    def _stopped() -> bool:
        return stop_event is not None and stop_event.is_set()

    schema_errs = validate_input_schema(inp)
    if schema_errs:
        raise ValueError("File đầu vào không hợp lệ: " + "; ".join(schema_errs))

    W = float(inp["W"])
    order_raw = {str(s): int(q) for s, q in inp["order"].items() if int(q) > 0}
    sizes = sort_sizes(list(order_raw.keys()))
    ord_vec = [order_raw[s] for s in sizes]
    total_order = sum(ord_vec)
    size_areas = _compute_size_areas(inp)
    total_piece_area_all = sum(size_areas[s] * order_raw[s] for s in sizes)
    pcs_per_size: dict[str, int] = defaultdict(int)
    for p in inp["pieces"]:
        sz = str(p["size"])
        if sz in order_raw:
            pcs_per_size[sz] += int(p["quantity"])

    D = len(sizes)
    area_vec = [size_areas[s] for s in sizes]
    pcs_vec = [pcs_per_size[s] for s in sizes]
    set_mm_vec = [area_vec[i] / W for i in range(D)]

    # Exact `manh_nhat/short_mix.py` table-length feasibility check on single sets
    limit_mm = float("inf") if max_table_length is None else float(max_table_length)
    for i, s in enumerate(sizes):
        s_pieces = [p for p in inp["pieces"] if str(p["size"]) == s]
        longest = max(
            (max(x for x, _ in p["vertices"]) - min(x for x, _ in p["vertices"]) for p in s_pieces),
            default=0.0,
        )
        if max(longest, set_mm_vec[i]) > limit_mm + 0.01:
            raise ValueError(
                f"Không thể lập kế hoạch với chiều dài bàn cắt {limit_mm:g} mm: "
                f"chỉ riêng 1 bộ cỡ {s} đã cần tối thiểu {max(longest, set_mm_vec[i]):.1f} mm."
            )

    # Exact `manh_nhat/short_mix.py` limits: auto_sets = 24 if D == 1 else 6, max_pieces = 130
    auto_sets = 24 if D == 1 else 6
    if max_sets_per_marker is not None:
        effective_max_sets = max(1, min(int(max_sets_per_marker), total_order))
    else:
        effective_max_sets = max(1, min(auto_sets, total_order))
        if max_table_length is not None:
            min_set_mm = min(set_mm_vec)
            cap_by_len = max(1, int(limit_mm / max(min_set_mm, 1.0)))
            effective_max_sets = max(1, min(effective_max_sets, cap_by_len))

    max_pieces_cap = 130

    # Detect fast unit-test mode vs real `manh_nhat` timed optimization
    fast_test_mode = (
        time_budget_sec is None
        and not continue_search
        and float(fast_time_sec) < 0.5
        and float(polish_time_sec) < 1.2
    )
    if time_budget_sec is not None:
        budget_sec = max(10.0, min(3600.0, float(time_budget_sec)))
    elif fast_test_mode:
        budget_sec = 8.0
    else:
        budget_sec = 60.0

    # Reserve ~2.0s at the end for final 3-strategy HiGHS MILP + strict Shapely validation
    milp_reserve_sec = 0.5 if fast_test_mode else min(3.5, max(1.8, budget_sec * 0.04))
    search_budget = max(3.0, budget_sec - milp_reserve_sec)

    # Build candidate universe matching `manh_nhat/short_mix.py` (supports arbitrary D >= 1)
    universe_vecs: list[tuple[int, ...]] = []
    seen_u: set[tuple[int, ...]] = set()
    if D == 1:
        for m_tot in range(1, effective_max_sets + 1):
            v = (m_tot,)
            if m_tot > ord_vec[0]:
                continue
            if m_tot > 1 and m_tot * pcs_vec[0] > max_pieces_cap:
                continue
            if m_tot > 1 and m_tot * set_mm_vec[0] > limit_mm:
                continue
            seen_u.add(v)
            universe_vecs.append(v)
    elif D <= 5:
        enum_max_sets = min(effective_max_sets, 6 if max_sets_per_marker is None else min(effective_max_sets, 8))
        for m_tot in range(1, enum_max_sets + 1):
            for comb in itertools.combinations_with_replacement(range(D), m_tot):
                vl = [0] * D
                for idx in comb:
                    vl[idx] += 1
                v = tuple(vl)
                if any(v[i] > ord_vec[i] for i in range(D)):
                    continue
                if m_tot > 1 and sum(v[i] * pcs_vec[i] for i in range(D)) > max_pieces_cap:
                    continue
                if m_tot > 1 and sum(v[i] * set_mm_vec[i] for i in range(D)) > limit_mm:
                    continue
                if v not in seen_u:
                    seen_u.add(v)
                    universe_vecs.append(v)
    else:
        # High-D adaptive coverage (D >= 6): balanced 1..2-set base + pairwise sums up to 6 sets
        cand_ratios_hd = generate_candidate_ratios(
            inp=inp,
            effective_max_sets=effective_max_sets,
            max_table_length=max_table_length,
            max_pool_size=max(64, D + 36),
            max_pieces_cap=max_pieces_cap,
        )
        base_vecs: list[tuple[int, ...]] = []
        for r in cand_ratios_hd:
            v = tuple(int(r.get(s, 0)) for s in sizes)
            if sum(v) > 0 and v not in seen_u:
                seen_u.add(v)
                universe_vecs.append(v)
                base_vecs.append(v)
        lp_max_sets = min(effective_max_sets, 6)
        for i in range(len(base_vecs)):
            if len(universe_vecs) >= 420:
                break
            for j in range(i, len(base_vecs)):
                if len(universe_vecs) >= 420:
                    break
                v = tuple(base_vecs[i][k] + base_vecs[j][k] for k in range(D))
                if v in seen_u or sum(v) > lp_max_sets:
                    continue
                if any(v[k] > ord_vec[k] for k in range(D)):
                    continue
                if sum(v[k] * pcs_vec[k] for k in range(D)) > max_pieces_cap:
                    continue
                if sum(v[k] * set_mm_vec[k] for k in range(D)) > limit_mm:
                    continue
                seen_u.add(v)
                universe_vecs.append(v)

    vec_to_rt_all = {
        v: tuple((sizes[i], v[i]) for i in range(D) if v[i] > 0)
        for v in universe_vecs
    }
    rt_to_vec_all = {rt: v for v, rt in vec_to_rt_all.items()}

    # Phase 1 initial queue matching `manh_nhat/short_mix.py`:
    # - D == 1: all 1..effective_max_sets sorted by set count
    # - 2 <= D <= 4: all 1..3-set mixes + (1,)*D
    # - D == 5: all 1..2-set mixes + (1,)*5
    # - D >= 6: all 1-set + balanced 2-set + (1,)*D
    if D <= 5:
        p1_cap = effective_max_sets if D == 1 else (3 if D <= 4 else 2)
        queue_vecs = sorted(
            (v for v in universe_vecs if sum(v) <= p1_cap),
            key=lambda v: (sum(v), v),
        )
        if D > 1:
            all_ones_v = tuple(1 for _ in range(D))
            if all_ones_v in seen_u and all_ones_v not in queue_vecs:
                queue_vecs.append(all_ones_v)
    else:
        queue_vecs = sorted(
            (v for v in universe_vecs if sum(v) <= 2),
            key=lambda v: (sum(v), v),
        )[: max(48, D * 3)]
        all_ones_v = tuple(1 for _ in range(D))
        if all_ones_v in seen_u and all_ones_v not in queue_vecs:
            queue_vecs.append(all_ones_v)

    # Also ensure GCD compact backbone is in universe (helps Plan 3 Minimal Markers on 3-plan web output)
    if D > 1:
        g_ord = _gcd_list(ord_vec)
        gcd_v = tuple(x // g_ord for x in ord_vec)
        if (
            sum(gcd_v) <= effective_max_sets
            and sum(gcd_v[i] * pcs_vec[i] for i in range(D)) <= max_pieces_cap
            and sum(gcd_v[i] * set_mm_vec[i] for i in range(D)) <= limit_mm
            and gcd_v not in seen_u
        ):
            seen_u.add(gcd_v)
            universe_vecs.append(gcd_v)
            rt_g = tuple((sizes[i], gcd_v[i]) for i in range(D) if gcd_v[i] > 0)
            vec_to_rt_all[gcd_v] = rt_g
            rt_to_vec_all[rt_g] = gcd_v

    ones_vecs = [v for v in universe_vecs if sum(v) == 1]
    ones_rts = [vec_to_rt_all[v] for v in ones_vecs]

    def _vec_pieces(v: tuple[int, ...]) -> int:
        return sum(v[i] * pcs_vec[i] for i in range(D))

    # Exact `manh_nhat` symmetry classification (free_180 even piece counts + per_set_one_way even sets)
    has_odd_qty_size = {
        s: any(int(p["quantity"]) % 2 != 0 for p in inp["pieces"] if str(p["size"]) == s)
        for s in sizes
    }
    if direction_mode == "per_set_one_way":
        has_odd_qty_size = {s: True for s in sizes}
    odd_qty_vec = [has_odd_qty_size[s] for s in sizes]
    sym_allowed_glob = direction_mode in ("free_180", "per_set_one_way") and (not piece_angles)

    def _kind(v: tuple[int, ...]) -> tuple[int, bool]:
        is_sym = sym_allowed_glob and all((v[i] % 2 == 0) or (not odd_qty_vec[i]) for i in range(D))
        return (sum(v), is_sym)

    def _probing(v: tuple[int, ...]) -> bool:
        return (D >= 5) or _kind(v)[1]

    # Exact `manh_nhat/short_mix.py` size-template borrowing (`dress`) setup
    shapes_np = {(str(p["size"]), str(p["id"])): np.asarray(p["vertices"], dtype=np.float64) for p in inp["pieces"]}
    size_catalogs = {
        s: sorted((str(p["id"]), int(p["quantity"])) for p in inp["pieces"] if str(p["size"]) == s)
        for s in sizes
    }
    can_dress = (
        D > 1
        and direction_mode == "free_180"
        and not piece_angles
        and min_gap_mm <= 0.0
        and all(size_catalogs[s] == size_catalogs[sizes[0]] for s in sizes)
    )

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

    # Also seed the 4-set even symmetric mixes right into Wave 1 on wide clusters (>= 24T):
    # they fit in the SAME 1st parallel wave (~5s) with zero wall-clock penalty and immediately
    # surface the 10 strongest Kaggle-champion 4-set symmetric mixes (S4, M2·L2, S2·XL2, etc.)!
    if (
        not fast_test_mode
        and total_slots >= 24
        and 2 <= D <= 4
        and sym_allowed_glob
        and effective_max_sets >= 4
    ):
        for v in universe_vecs:
            if sum(v) == 4 and _kind(v)[1] and v not in queue_vecs:
                queue_vecs.append(v)

    pool_best: dict[tuple[tuple[str, int], ...], dict[str, Any]] = {}
    # Top-3 Diverse Elite Archive per mix: [(length_mm, fingerprint, res_dict), ...] sorted by length_mm.
    # Always keeps pool_best[rt] at index 0 plus up to 2 structurally distinct near-optimal topologies
    # so warm-starts, `dress()` transfers, and `--stitch` crossovers never collapse into a single valley!
    ARCHIVE_K = 3
    pool_archive: dict[tuple[tuple[str, int], ...], list[tuple[float, tuple[tuple[str, str, float, float], ...], dict[str, Any]]]] = {}
    runs_count: dict[tuple[tuple[str, int], ...], int] = {}

    def _layout_fingerprint(
        placements: list[dict[str, Any]],
        length_mm: float,
    ) -> tuple[tuple[str, str, float, float], ...]:
        inv_l = 1.0 / max(length_mm, 1.0)
        inv_w = 1.0 / max(W, 1.0)
        pts: list[tuple[str, str, float, float]] = []
        for p in placements:
            verts = p.get("vertices")
            if not verts:
                continue
            xs0 = min(pt[0] for pt in verts)
            xs1 = max(pt[0] for pt in verts)
            ys0 = min(pt[1] for pt in verts)
            ys1 = max(pt[1] for pt in verts)
            pts.append(
                (
                    str(p["size"]),
                    str(p["piece_id"]),
                    0.5 * (xs0 + xs1) * inv_l,
                    0.5 * (ys0 + ys1) * inv_w,
                )
            )
        pts.sort()
        return tuple(pts)

    def _fp_dist(
        a: tuple[tuple[str, str, float, float], ...],
        b: tuple[tuple[str, str, float, float], ...],
    ) -> float:
        n = len(a)
        if n == 0 or n != len(b):
            return 1.0
        d0 = sum(abs(x[2] - y[2]) + abs(x[3] - y[3]) for x, y in zip(a, b)) / n
        # 180°-flipped global marker invariance within each (size, piece_id) group
        d1_sum = 0.0
        i = 0
        while i < n:
            key = (a[i][0], a[i][1])
            j = i + 1
            while j < n and (a[j][0], a[j][1]) == key:
                j += 1
            for k in range(i, j):
                m = j - 1 - (k - i)
                d1_sum += abs((1.0 - a[k][2]) - b[m][2]) + abs((1.0 - a[k][3]) - b[m][3])
            i = j
        d1 = d1_sum / n
        return d0 if d0 < d1 else d1

    def _record_result(rt: tuple[tuple[str, int], ...], res: dict[str, Any]) -> bool:
        res_len = float(res["length_mm"])
        prev_best = float(pool_best[rt]["length_mm"]) if rt in pool_best else float("inf")
        improved = res_len < prev_best
        if improved:
            pool_best[rt] = res
        cur_best = min(res_len, prev_best)
        arch = pool_archive.get(rt)
        if arch is None:
            fp = _layout_fingerprint(res.get("placements") or [], res_len)
            pool_archive[rt] = [(res_len, fp, res)]
            return improved
        # Only admit near-optimal layouts (within +1.5% of best) into the diverse archive
        if not improved and res_len > cur_best * 1.015:
            return False
        fp = _layout_fingerprint(res.get("placements") or [], res_len)
        for idx_a, (a_len, a_fp, _) in enumerate(arch):
            if _fp_dist(fp, a_fp) < 0.045:
                if res_len < a_len:
                    arch[idx_a] = (res_len, fp, res)
                    arch.sort(key=lambda x: x[0])
                return improved
        arch.append((res_len, fp, res))
        arch.sort(key=lambda x: x[0])
        if len(arch) > ARCHIVE_K:
            del arch[ARCHIVE_K:]
        return improved

    init_queue_vecs: list[tuple[int, ...]] = []
    if use_cache:
        for v in queue_vecs:
            rt = vec_to_rt_all[v]
            hit = get_cached_marker(
                inp,
                pattern_hash,
                dict(rt),
                direction_mode=direction_mode,
                piece_angles=piece_angles,
                min_gap_mm=min_gap_mm,
            )
            if hit is not None:
                _record_result(rt, hit)
                runs_count[rt] = 1
            else:
                init_queue_vecs.append(v)
        for v, rt in vec_to_rt_all.items():
            if rt not in pool_best:
                hit = get_cached_marker(
                    inp,
                    pattern_hash,
                    dict(rt),
                    direction_mode=direction_mode,
                    piece_angles=piece_angles,
                    min_gap_mm=min_gap_mm,
                )
                if hit is not None:
                    _record_result(rt, hit)
                    runs_count[rt] = 1
    else:
        init_queue_vecs = list(queue_vecs)

    # Wave-1 full-cluster saturation (#2): when wide clusters (>= 16T, e.g. 68T) have spare
    # idle slots right at t = 0s, fill them immediately with a 2nd independent seed for
    # multi-set mixes (4-set even-sym first, then 2-set even-sym, then 3-set/2-set).
    # Zero extra wall-clock time; cuts Phase-1 LP-pricing seed variance dramatically!
    if not fast_test_mode and total_slots >= 16 and 0 < len(init_queue_vecs) < total_slots:
        spare = total_slots - len(init_queue_vecs)
        multi_cands = [v for v in init_queue_vecs if sum(v) >= 2]
        if not multi_cands:
            multi_cands = list(init_queue_vecs)
        multi_cands.sort(
            key=lambda v: (
                0 if (_kind(v)[1] and sum(v) >= 4) else (1 if _kind(v)[1] else 2),
                -sum(v),
                v,
            )
        )
        extra_wave1: list[tuple[int, ...]] = []
        round_cap = 2 if D == 1 else 1
        for _ in range(round_cap):
            for v in multi_cands:
                if len(extra_wave1) >= spare:
                    break
                extra_wave1.append(v)
            if len(extra_wave1) >= spare:
                break
        init_queue_vecs.extend(extra_wave1)

    seed_eff = int(seed_base) if seed_base is not None else (int(time.time() * 1000) % 100000)

    # Cluster-aware `base_t` scaling:
    # - Small machines (< 16T): exact `manh_nhat/short_mix.py` formula
    # - Large clusters (>= 16T, e.g. 68T): keep Wave 1 lean (~4-10s) so 70%+ of budget powers deep Phase 3!
    if fast_test_mode:
        base_t = max(0.30, float(fast_time_sec))
    elif total_slots >= 16:
        base_t = min(
            max(3.5, 0.08 * search_budget),
            10.0,
            max(1.5, 0.22 * search_budget * total_slots / max(1, len(init_queue_vecs))),
        )
    else:
        base_t = min(6.0, max(1.2, 0.30 * search_budget * total_slots / max(1, len(init_queue_vecs))))

    def _fits_rt(rt: tuple[tuple[str, int], ...]) -> bool:
        return rt in pool_best and float(pool_best[rt]["length_mm"]) <= limit_mm + 0.005

    def _parts_vec(v: tuple[int, ...]) -> tuple[float, tuple[int, ...], tuple[int, ...]] | None:
        found: tuple[float, tuple[int, ...], tuple[int, ...]] | None = None
        for a_rt, a_res in pool_best.items():
            a_v = rt_to_vec_all.get(a_rt)
            if a_v is None:
                continue
            b_v = tuple(v[i] - a_v[i] for i in range(D))
            if min(b_v) < 0:
                continue
            b_rt = vec_to_rt_all.get(b_v)
            if b_rt is not None and b_rt in pool_best:
                cand_L = float(a_res["length_mm"]) + float(pool_best[b_rt]["length_mm"])
                if found is None or cand_L < found[0]:
                    found = (cand_L, a_v, b_v)
        return found

    # Live optimization observer state (low-overhead throttled updates piggybacked on status poll)
    live_history: list[dict[str, float]] = []
    live_best_state: dict[str, Any] = {
        "phase_code": "phase_1",
        "phase_label": "Pha 1: Khởi động phối cỡ ngắn",
        "elapsed_sec": 0.0,
        "budget_sec": round(budget_sec, 1),
        "jobs_completed": 0,
        "active_jobs": 0,
        "mixes_tested": len(pool_best),
        "valid_mixes": 0,
        "best_efficiency_pct": None,
        "best_fabric_m": None,
        "best_waste_m": None,
        "best_num_markers": None,
        "best_markers_preview": [],
        "history": live_history,
    }
    last_live_eval_t = 0.0
    last_best_eff = -1.0
    live_milp_rts: set[tuple[tuple[str, int], ...]] = set()
    live_milp_shares: dict[tuple[tuple[str, int], ...], float] = {}

    def _emit_live(phase_code: str, phase_label: str, jobs_done: int, n_active: int, force_eval: bool = False) -> None:
        nonlocal last_live_eval_t, last_best_eff
        now = time.perf_counter()
        el = now - t_start
        done_rts_now = [rt for rt in pool_best if _fits_rt(rt)]
        live_best_state["phase_code"] = phase_code
        live_best_state["phase_label"] = phase_label
        live_best_state["elapsed_sec"] = round(el, 1)
        live_best_state["jobs_completed"] = jobs_done
        live_best_state["active_jobs"] = n_active
        live_best_state["mixes_tested"] = len(pool_best)
        live_best_state["valid_mixes"] = len(done_rts_now)

        # Compute exact current best cutting plan KPIs at most once per ~1.1s (tiny <20ms HiGHS MILP!)
        if (force_eval or (now - last_live_eval_t) >= 1.1) and all(rt in pool_best and _fits_rt(rt) for rt in ones_rts):
            last_live_eval_t = now
            try:
                cand_rts = list(done_rts_now)
                cand_vecs = [[dict(rt).get(s, 0) for s in sizes] for rt in cand_rts]
                cand_lens = [float(pool_best[rt]["length_mm"]) for rt in cand_rts]
                if len(cand_rts) > 40:
                    lp_q = linprog(
                        np.array(cand_lens, dtype=np.float64),
                        A_eq=np.array(cand_vecs, dtype=np.float64).T,
                        b_eq=np.array(ord_vec, dtype=np.float64),
                        method="highs",
                    )
                    if lp_q.status == 0 and lp_q.eqlin is not None and lp_q.eqlin.marginals is not None:
                        pr_q = np.asarray(lp_q.eqlin.marginals, dtype=np.float64)
                        if float(np.sum(pr_q)) < 0.0:
                            pr_q = -pr_q
                        idxs_q = sorted(
                            range(len(cand_rts)),
                            key=lambda i: (
                                sum(cand_vecs[i]) > 1,
                                cand_lens[i] / max(float(np.dot(pr_q, cand_vecs[i])), 1e-9),
                            ),
                        )[:40]
                        cand_rts = [cand_rts[i] for i in idxs_q]
                        cand_vecs = [cand_vecs[i] for i in idxs_q]
                        cand_lens = [cand_lens[i] for i in idxs_q]
                L_q = np.array(cand_lens, dtype=np.float64)
                sol_q = _solve_milp_instance(
                    sizes,
                    ord_vec,
                    cand_vecs,
                    cand_lens,
                    cost_p=L_q,
                    cost_y=np.full(len(cand_rts), 2.0, dtype=np.float64),
                    time_limit=0.18,
                    mip_rel_gap=1e-3,
                )
                if sol_q is not None:
                    q_plies, q_fab_mm, q_nm = sol_q
                    q_eff = (total_piece_area_all / max(q_fab_mm * W, 1.0)) * 100.0
                    q_fab_m = q_fab_mm / 1000.0
                    q_waste_m = max(0.0, q_fab_m - (total_piece_area_all / W) / 1000.0)
                    # Keep monotonically non-decreasing best observer readout
                    if q_eff >= last_best_eff - 1e-4:
                        live_milp_rts.clear()
                        live_milp_shares.clear()
                        denom_fab = max(float(q_fab_mm), 1.0)
                        for k_i, pl in enumerate(q_plies):
                            if pl > 0:
                                live_milp_rts.add(cand_rts[k_i])
                                live_milp_shares[cand_rts[k_i]] = (float(pl) * cand_lens[k_i]) / denom_fab
                        previews = []
                        for k_i, pl in sorted(
                            ((i, p) for i, p in enumerate(q_plies) if p > 0),
                            key=lambda x: -(x[1] * cand_lens[x[0]]),
                        )[:6]:
                            r_tag = "·".join(f"{s}{c}" for s, c in cand_rts[k_i])
                            previews.append(f"{r_tag} ×{pl}")
                        live_best_state["best_efficiency_pct"] = round(q_eff, 2)
                        live_best_state["best_fabric_m"] = round(q_fab_m, 2)
                        live_best_state["best_waste_m"] = round(q_waste_m, 2)
                        live_best_state["best_num_markers"] = int(q_nm)
                        live_best_state["best_markers_preview"] = previews
                        if q_eff > last_best_eff + 0.01 or not live_history:
                            last_best_eff = q_eff
                            live_history.append(
                                {
                                    "t": round(el, 1),
                                    "eff": round(q_eff, 2),
                                    "fab": round(q_fab_m, 2),
                                }
                            )
                            if len(live_history) > 40:
                                del live_history[1 : len(live_history) - 39]
            except Exception:
                pass

        if live_cb is not None:
            live_cb(
                {
                    **live_best_state,
                    "best_markers_preview": list(live_best_state["best_markers_preview"]),
                    "history": list(live_history),
                }
            )

    # ------------------------------------------------------------------
    # MAIN `manh_nhat/short_mix.py` 3-PHASE BARRIER-FREE SEARCH LOOP
    # Phase 1: Initial short mixes (`--profile fast_fail --symmetry on`)
    # Phase 2: Adaptive LP Shadow-Price Column Generation + `unseen_hope`
    # Phase 3 (from 55% of budget): Deep focus + `dress()` template transfer
    #          (`--warm-step 0.01`) + fresh `--symmetry on` + warm (`0.0015`)
    # ------------------------------------------------------------------
    _emit(
        "phase_a",
        10,
        f"Pha 1: Khởi động {len(init_queue_vecs)} phối cỡ ngắn trên {total_slots} luồng (manh_nhat)...",
    )
    _emit_live("phase_1", "Pha 1: Khởi động phối cỡ ngắn", 0, 0, force_eval=False)

    t_loop = time.perf_counter()

    def _left() -> float:
        return search_budget - (time.perf_counter() - t_loop)

    busy_count: dict[tuple[tuple[str, int], ...], int] = defaultdict(int)
    deep_runs: dict[tuple[tuple[str, int], ...], int] = {}
    warm_turns: dict[tuple[tuple[str, int], ...], int] = {}
    gain_map: dict[tuple[int, bool], list[float]] = {}
    probes_map: dict[tuple[int, bool], int] = {}
    expected_map: dict[tuple[tuple[str, int], ...], float] = {}
    worn_templates: set[tuple[tuple[int, ...], tuple[int, ...], float, int]] = set()
    worn_stitches: set[tuple[tuple[int, ...], tuple[int, ...], tuple[int, ...], float, float]] = set()
    seed_seq = 0
    deep_seq = 0
    jobs_done = 0
    # Cluster-aware Phase 2 -> Phase 3 -> Phase 4 timeline:
    # - < 12T laptop: exact `manh_nhat` 0.55 (3 phases)
    # - 12..20T cluster: 0.40
    # - >= 21T cluster (e.g. 68T): 0.25..0.30 AND absolute Phase-2 cap (45-65s) so 5-10 min
    #   runs don't stall in Phase 2 after all mixes are screened -> devote 85-90% to deep waves!
    if total_slots >= 21:
        final_from = 0.25 if search_budget >= 120.0 else 0.30
        p2_wall_cap = (
            max(45.0, min(65.0, 20.0 + 0.10 * search_budget))
            if search_budget >= 180.0
            else search_budget * final_from
        )
        phase3_start_sec = min(search_budget * final_from, p2_wall_cap)
    elif total_slots >= 12:
        final_from = 0.40
        phase3_start_sec = search_budget * final_from
    else:
        final_from = 0.55
        phase3_start_sec = search_budget * final_from

    is_wide_cluster = total_slots >= 16
    max_par_per_mix = max(2, total_slots // 4)
    p34_span = max(1.0, search_budget - phase3_start_sec)
    # Phase 4 (Post-MILP All-In Focus): activates on wide clusters (>= 16T) for budgets >= 45s.
    # - On 60s runs: last ~14s (50% of Phase-3 threads run full 36s deep trajectories unbroken,
    #   while the other 50% checkpoint at ~24s and relaunch into Phase-4 branched warm-start!)
    # - On >= 90s runs: last 24% of Phase 3+4 (~32s on 180s, ~60s on 300s, ~127s on 600s)
    if is_wide_cluster and search_budget >= 45.0:
        if search_budget < 90.0:
            phase4_start_sec = search_budget - min(16.0, p34_span * 0.35)
        else:
            phase4_start_sec = phase3_start_sec + p34_span * 0.76
    else:
        phase4_start_sec = search_budget + 100.0  # disabled on tiny budgets / small laptops

    def _unseen_hope(v: tuple[int, ...]) -> float:
        k = _kind(v)
        if not _probing(v):
            return 0.008
        every = [g for vals in gain_map.values() for g in vals]
        if len(every) < 2:
            return 0.03 if sum(probes_map.values()) < 2 else 0.008
        seen_g = gain_map.get(k, [])
        return max(0.004, min(0.05, float(np.mean(seen_g or every)) + 0.004))

    def _pick_archive_warm(rt: tuple[tuple[str, int], ...]) -> list[dict[str, Any]]:
        """Select a warm-start layout cycling across the Top-3 Diverse Elite Archive
        (weighted 60% #1, 20% #2, 20% #3 so we exploit the champion without single-valley collapse)."""
        arch = pool_archive.get(rt)
        if not arch:
            return pool_best[rt]["placements"]
        wt = warm_turns.get(rt, 0)
        warm_turns[rt] = wt + 1
        pick_order = (0, 0, 1, 0, 2)
        slot = pick_order[wt % len(pick_order)]
        if slot >= len(arch):
            slot = 0
        return arch[slot][2]["placements"]

    def _pick_template(dst_v: tuple[int, ...]) -> list[dict[str, Any]] | None:
        if not can_dress or sum(dst_v) < 2:
            return None
        found: list[tuple[float, tuple[int, ...], int, float, dict[str, Any]]] = []
        for q_rt, arch in pool_archive.items():
            q_v = rt_to_vec_all.get(q_rt)
            if q_v is None or q_v == dst_v or sum(q_v) != sum(dst_v):
                continue
            far = sum(abs(a - b) for a, b in zip(q_v, dst_v)) / 2.0
            q_area_len = float(sum(q_v[i] * set_mm_vec[i] for i in range(D)))
            for arch_idx, (q_len, _fp, q_res) in enumerate(arch):
                if arch_idx > 1:
                    break
                key_t = (dst_v, q_v, round(q_len, 2), arch_idx)
                if key_t in worn_templates:
                    continue
                score_t = q_area_len / max(q_len, 1.0) - 0.004 * far - 0.0015 * arch_idx
                found.append((score_t, q_v, arch_idx, q_len, q_res))
        if not found:
            return None
        _, best_qv, best_aidx, best_qlen, best_qres = max(found, key=lambda x: x[0])
        worn_templates.add((dst_v, best_qv, round(best_qlen, 2), best_aidx))
        return _dress_layout_for_mix(best_qres["placements"], shapes_np, sizes, dst_v, W)

    def _pick_stitch_crossover(
        dst_v: tuple[int, ...],
        dst_rt: tuple[tuple[str, int], ...],
        strict_tol: float = 1.045,
    ) -> list[list[dict[str, Any]]] | None:
        """Building-block `--stitch` crossover from latest improved sub-blocks in the Top-3 Archive."""
        if sum(dst_v) < 2 or dst_rt not in pool_best:
            return None
        best_dst_len = float(pool_best[dst_rt]["length_mm"])
        max_sum_len = best_dst_len * strict_tol
        best_cand: tuple[float, tuple[int, ...], tuple[int, ...], float, float, dict[str, Any], dict[str, Any]] | None = None
        for a_rt, a_arch in pool_archive.items():
            a_v = rt_to_vec_all.get(a_rt)
            if a_v is None or sum(a_v) >= sum(dst_v):
                continue
            b_v = tuple(dst_v[i] - a_v[i] for i in range(D))
            if min(b_v) < 0 or a_v > b_v:
                continue
            b_rt = vec_to_rt_all.get(b_v)
            if b_rt is None or b_rt not in pool_archive:
                continue
            b_arch = pool_archive[b_rt]
            for a_len, _, a_res in a_arch[:2]:
                for b_len, _, b_res in b_arch[:2]:
                    tot_l = a_len + b_len
                    if tot_l > max_sum_len:
                        continue
                    key_s = (dst_v, a_v, b_v, round(a_len, 1), round(b_len, 1))
                    if key_s in worn_stitches:
                        continue
                    if best_cand is None or tot_l < best_cand[0]:
                        best_cand = (tot_l, a_v, b_v, a_len, b_len, a_res, b_res)
        if best_cand is None:
            return None
        _, a_v, b_v, a_len, b_len, a_res, b_res = best_cand
        worn_stitches.add((dst_v, a_v, b_v, round(a_len, 1), round(b_len, 1)))
        return [a_res["placements"], b_res["placements"]]

    def _pick_focused_basis_job(
        done_rts: list[tuple[tuple[str, int], ...]],
        prices: np.ndarray,
        lp_x: np.ndarray | None,
        lp_obj: float,
        in_phase3: bool,
        in_phase4: bool = False,
        elapsed_loop: float = 0.0,
    ) -> tuple[tuple[tuple[str, int], ...], float, list[list[dict[str, Any]]] | None, float | None, str] | None:
        nonlocal deep_seq
        # Leave small LP2 + network completion cushion on wide clusters so jobs finish cleanly within max_time_sec!
        pad_tail = 3.2 if ((in_phase3 or in_phase4) and is_wide_cluster and search_budget >= 30.0) else 0.5
        rem = _left() - pad_tail
        if rem < 1.3:
            return None

        # Compute exact LP fabric share per done mix so high-impact winners get the lion's share of deep seeds
        lp_share: dict[tuple[tuple[str, int], ...], float] = {}
        if lp_x is not None and lp_obj > 1.0:
            for idx_b, x_val in enumerate(lp_x):
                xv = float(x_val)
                if xv > 1e-4:
                    rt_b = done_rts[idx_b]
                    lp_share[rt_b] = (float(pool_best[rt_b]["length_mm"]) * xv) / lp_obj

        rc_map: dict[tuple[tuple[str, int], ...], float] = {}
        for rt in done_rts:
            w = max(1.0, float(np.dot(prices, rt_to_vec_all[rt])))
            rc_map[rt] = (float(pool_best[rt]["length_mm"]) - w) / w

        ranked_rc = sorted(done_rts, key=lambda rt: (rc_map[rt], rt_to_vec_all[rt]))

        # Phase 4 (Post-MILP All-In Focus): lift the Phase-3 `total_slots // 4` cap!
        # Allocate ~80% of cluster threads directly to active MILP winners weighted by fabric share,
        # while reserving ~20% for the Top-3 closest non-winner runner-ups so late comebacks stay alive!
        p4_caps: dict[tuple[tuple[str, int], ...], int] = {}
        p4_winners: set[tuple[tuple[str, int], ...]] = set()
        if in_phase4 and is_wide_cluster:
            done_set_check = set(done_rts)
            w_weights: dict[tuple[tuple[str, int], ...], float] = {
                rt: sh for rt, sh in live_milp_shares.items() if rt in done_set_check and sh > 1e-4
            }
            if not w_weights:
                w_weights = {rt: sh for rt, sh in lp_share.items() if sh > 1e-4}
            tot_w = sum(w_weights.values())
            if tot_w > 1e-6:
                p4_winners = set(w_weights.keys())
                winner_budget_slots = max(len(w_weights) * 4, int(round(total_slots * 0.80)))
                max_single_cap = max(8, int(round(total_slots * 0.65)))
                for rt, sh in w_weights.items():
                    p4_caps[rt] = max(6, min(max_single_cap, int(round(winner_budget_slots * (sh / tot_w)))))
                # Add Top-3 closest runner-ups (20% of cluster) to prevent premature lock-in
                runner_cap = max(3, total_slots // 14)
                n_ru = 0
                for rt in ranked_rc:
                    if rt not in p4_caps:
                        p4_caps[rt] = runner_cap
                        n_ru += 1
                        if n_ru >= 3:
                            break
                pool_cands = list(p4_caps.keys())
            else:
                in_phase4 = False

        if not in_phase4:
            # Phase 3 (wide clusters >= 16T): lock focus strictly to Top-K contenders (LP basis +
            # current MILP winners + closest runner-ups) with diversity-protecting caps so comebacks happen!
            if is_wide_cluster:
                k_cap = 16 if (search_budget >= 120.0 and total_slots >= 48) else 14
                k_focus = min(len(done_rts), max(8, min(k_cap, total_slots // 4)))
                focus_set: set[tuple[tuple[str, int], ...]] = set(lp_share.keys()) | (live_milp_rts & set(done_rts))
                for rt in ranked_rc:
                    if len(focus_set) >= k_focus:
                        break
                    focus_set.add(rt)
                pool_cands = list(focus_set)
            else:
                pool_cands = done_rts

        def _cap_for(rt: tuple[tuple[str, int], ...]) -> int:
            if in_phase4 and rt in p4_caps:
                return p4_caps[rt]
            if not is_wide_cluster:
                return max_par_per_mix
            sh = max(lp_share.get(rt, 0.0), live_milp_shares.get(rt, 0.0))
            if sh >= 0.15:
                return max(6, total_slots // 4)
            if sh > 0.0 or rt in live_milp_rts:
                return max(4, total_slots // 6)
            return max(2, total_slots // 12)

        rest = [rt for rt in pool_cands if busy_count[rt] < _cap_for(rt)]
        if not rest:
            rest = [rt for rt in done_rts if busy_count[rt] < max_par_per_mix]
        if not rest:
            return None

        def _focus_score(rt: tuple[tuple[str, int], ...]) -> tuple[float, tuple[int, ...]]:
            if in_phase4 and rt in p4_caps:
                # Fill MILP winners proportionally to their fabric-share cap first, then runner-ups!
                cap_r = max(1, p4_caps[rt])
                fill_ratio = busy_count[rt] / cap_r
                tier = 0.0 if rt in p4_winners else 0.35
                # Tie-break slightly toward winners with lower efficiency (higher improvement headroom!)
                v_r = rt_to_vec_all[rt]
                eff_r = float(sum(v_r[i] * set_mm_vec[i] for i in range(D))) / max(float(pool_best[rt]["length_mm"]), 1.0)
                return (tier + fill_ratio + 0.05 * eff_r + 0.0005 * deep_runs.get(rt, 0), v_r)
            sh = max(lp_share.get(rt, 0.0), live_milp_shares.get(rt, 0.0))
            cnt = deep_runs.get(rt, 0) + busy_count[rt]
            if is_wide_cluster:
                if sh >= 0.15:
                    bonus, pen = -0.0080, 0.0006
                elif sh > 0.0 or rt in live_milp_rts:
                    bonus, pen = -0.0040, 0.0010
                else:
                    bonus, pen = 0.0, 0.0018
                return (rc_map[rt] + bonus + pen * cnt, rt_to_vec_all[rt])
            return (rc_map[rt] + 0.0025 * cnt, rt_to_vec_all[rt])

        chosen_rt = min(rest, key=_focus_score)
        d_cnt = deep_runs.get(chosen_rt, 0) + 1
        deep_runs[chosen_rt] = d_cnt
        deep_seq += 1
        v_ch = rt_to_vec_all[chosen_rt]
        n_pcs = _vec_pieces(v_ch)

        if not in_phase3 and not in_phase4:
            # Overflow spare Phase-2 threads onto basis contenders with medium duration
            t_job = min(rem, max(4.0, base_t * 2.0) * max(0.7, min(1.3, n_pcs / 55.0)))
        elif in_phase4 and is_wide_cluster:
            # Phase 4 (Post-MILP All-In Waves):
            # - rem <= 85s: 75% run straight to end (deep!), 25% checkpoint mid-wave if rem >= 40s
            # - rem > 85s (e.g. 600s run has ~125s Phase 4): 60% run full deep trajectory (~115s),
            #   40% split into 2 waves (~58s + ~57s) so wave 2 warms off wave-1 breakthroughs!
            pcs_scale = max(0.85, min(1.15, n_pcs / 60.0))
            if rem <= 85.0:
                if rem >= 40.0 and (deep_seq % 4 == 0):
                    t_job = min(rem, max(16.0, rem * 0.48 * pcs_scale))
                else:
                    t_job = min(rem, max(8.0, rem * 0.94))
            else:
                if deep_seq % 5 in (0, 1):
                    t_job = min(rem, max(35.0, rem * 0.48 * pcs_scale))
                else:
                    t_job = min(rem, max(60.0, rem * 0.94))
        elif is_wide_cluster:
            # Phase 3 (Multi-Scale Deep Island Waves on 68T):
            # Empirically, 80-100pc markers need long unbroken 90-140s trajectories to break 86.5-87.5%,
            # so NEVER chop all threads into short 45-50s waves! Instead run two coupled time-scales:
            # - Deep backbone (60-75% of threads): true 90-140s deep trajectories up to phase4_start!
            # - Fast exchange layer (25-40% of threads): half-length waves feeding Top-3 Archive,
            #   `dress()` templates, and `--stitch` sub-blocks continuously between generations!
            pcs_scale = max(0.82, min(1.18, n_pcs / 60.0))
            p3_rem = max(0.0, phase4_start_sec - elapsed_loop)
            if search_budget < 90.0:
                # 60s runs: 75% run full unbroken ~36s deep trajectories to end; 25% checkpoint at phase4_start!
                if p3_rem >= 10.0 and (deep_seq % 4 == 0):
                    t_job = min(rem, max(10.0, p3_rem * 0.96 * pcs_scale))
                else:
                    t_job = min(rem, max(12.0, rem * 0.94))
            elif p3_rem > 145.0:
                # Long runs (300s-600s): 60% deep 100-140s waves + 40% ~60-75s exchange waves
                n_deep = max(2, int(math.ceil(p3_rem / 135.0)))
                deep_wave = max(85.0, min(145.0, p3_rem / n_deep))
                if deep_seq % 5 in (0, 1):
                    t_job = min(rem, max(35.0, deep_wave * 0.52 * pcs_scale))
                else:
                    t_job = min(rem, deep_wave * pcs_scale)
            else:
                # Medium runs / final Phase-3 span (e.g. 180s -> p3_rem ~ 100s):
                # 60% run full ~95s deep trajectory straight to phase4_start; 40% run ~48s exchange wave!
                target_w = max(20.0, p3_rem * 0.96)
                if target_w >= 48.0 and (deep_seq % 5 in (0, 1)):
                    t_job = min(rem, max(22.0, target_w * 0.50 * pcs_scale))
                else:
                    t_job = min(rem, target_w * pcs_scale)
        else:
            t_job = min(
                _left() - 0.3,
                max(5.0, 0.13 * search_budget) * max(0.6, min(1.5, n_pcs / 60.0)),
            )

        if t_job < 1.2:
            return None

        # Symmetry-aware strategy portfolio per mix:
        # - Even symmetric mixes (`is_sym_mix`): keep ~45-50% fresh `--symmetry on` (since warm/stitch
        #   runs disable FLAT_SYM!) + Top-3 Archive warm-start + `dress()` + strict `--stitch` only
        #   when sub-blocks rival the symmetric layout (`<= 1.008x`).
        # - Non-symmetric mixes: full Archive warm-start + `dress()` + `--stitch` crossover + fresh!
        is_sym_mix = _kind(v_ch)[1]
        slot_m = d_cnt % 6
        if in_phase4 and t_job < 20.0:
            # Short branched Phase-4 sprint (final ~13s on 60s run): extend depth via Top-3 Archive
            # warm-start + `dress()` rather than starting cold short runs!
            prof = "balanced" if (d_cnt % 4 == 3) else "fast_fail"
            if slot_m in (0, 1, 3):
                return chosen_rt, t_job, [_pick_archive_warm(chosen_rt)], 0.0015, prof
            if slot_m == 2:
                dressed_pls = _pick_template(v_ch)
                if dressed_pls is not None:
                    return chosen_rt, t_job, [dressed_pls], 0.01, "fast_fail"
                return chosen_rt, t_job, [_pick_archive_warm(chosen_rt)], 0.0015, prof
            if slot_m == 4:
                st_pls = _pick_stitch_crossover(v_ch, chosen_rt, strict_tol=(1.008 if is_sym_mix else 1.045))
                if st_pls is not None:
                    return chosen_rt, t_job, st_pls, 0.0015, "fast_fail"
                return chosen_rt, t_job, [_pick_archive_warm(chosen_rt)], 0.0015, prof
            return chosen_rt, t_job, None, None, prof

        prof = "balanced" if ((in_phase3 or in_phase4) and slot_m == 5) else ("thorough" if (in_phase4 and d_cnt % 12 == 9) else "fast_fail")
        if is_sym_mix:
            # Symmetric mixes: 0,3 -> Archive Warm (33%) | 1 -> Dress (17%, fallback fresh) |
            # 2,4,5 -> Fresh `--symmetry on` (50%, with slot 4 trying strict stitch only if <= 1.008x)
            if slot_m == 1:
                dressed_pls = _pick_template(v_ch)
                if dressed_pls is not None:
                    return chosen_rt, t_job, [dressed_pls], 0.01, "fast_fail"
            elif slot_m == 4:
                st_pls = _pick_stitch_crossover(v_ch, chosen_rt, strict_tol=1.008)
                if st_pls is not None:
                    return chosen_rt, t_job, st_pls, 0.0015, "fast_fail"
            elif slot_m in (0, 3):
                return chosen_rt, t_job, [_pick_archive_warm(chosen_rt)], 0.0015, prof
        else:
            # Non-symmetric mixes: 0,3 -> Archive Warm (33%) | 1 -> Dress (17%) | 4 -> Stitch (17%) | 2,5 -> Fresh (33%)
            if slot_m == 1:
                dressed_pls = _pick_template(v_ch)
                if dressed_pls is not None:
                    return chosen_rt, t_job, [dressed_pls], 0.01, "fast_fail"
            elif slot_m == 4:
                st_pls = _pick_stitch_crossover(v_ch, chosen_rt, strict_tol=1.045)
                if st_pls is not None:
                    return chosen_rt, t_job, st_pls, 0.0015, "fast_fail"
                dressed_pls = _pick_template(v_ch)
                if dressed_pls is not None:
                    return chosen_rt, t_job, [dressed_pls], 0.01, "fast_fail"
            elif slot_m in (0, 3):
                return chosen_rt, t_job, [_pick_archive_warm(chosen_rt)], 0.0015, prof

        if (
            (in_phase3 or in_phase4)
            and direction_mode == "per_set_one_way"
            and not is_sym_mix
            and d_cnt % 5 == 4
        ):
            prof = "all_zero"
        return chosen_rt, t_job, None, None, prof

    def _pick_next_job() -> tuple[tuple[tuple[str, int], ...], float, list[list[dict[str, Any]]] | None, float | None, str] | None:
        if init_queue_vecs:
            v = init_queue_vecs.pop(0)
            rt = vec_to_rt_all[v]
            n_pcs = _vec_pieces(v)
            if fast_test_mode:
                t_job = base_t
            else:
                t_job = min(max(0.6, _left() - 0.3), base_t * max(0.5, min(1.6, n_pcs / 45.0)))
            return rt, t_job, None, None, "fast_fail"

        if fast_test_mode or _left() < 1.5 or _stopped():
            return None

        # Squeeze any 1-set mix that still exceeds table length before LP pricing
        short_ones = [rt for rt in ones_rts if busy_count[rt] == 0 and not _fits_rt(rt)]
        if short_ones:
            rt = min(short_ones, key=lambda r: runs_count.get(r, 0))
            nr = runs_count.get(rt, 0)
            t_job = min(_left() - 0.3, base_t * (2 + nr))
            if t_job < 1.2:
                return None
            if rt in pool_best and nr % 2 == 1:
                return rt, t_job, [pool_best[rt]["placements"]], 0.0015, "fast_fail"
            return rt, t_job, None, None, "fast_fail"

        done_rts = [rt for rt in pool_best if _fits_rt(rt)]
        if not done_rts:
            return None

        done_vecs = [rt_to_vec_all[rt] for rt in done_rts]
        lp_res = linprog(
            np.array([float(pool_best[rt]["length_mm"]) for rt in done_rts], dtype=np.float64),
            A_eq=np.array(done_vecs, dtype=np.float64).T,
            b_eq=np.array(ord_vec, dtype=np.float64),
            method="highs",
        )
        if lp_res.status != 0 or lp_res.eqlin is None or lp_res.eqlin.marginals is None:
            return None
        prices = np.asarray(lp_res.eqlin.marginals, dtype=np.float64)
        if float(np.sum(prices)) < 0.0:
            prices = -prices
        lp_obj = float(lp_res.fun) if lp_res.fun is not None else 0.0

        elapsed_loop = time.perf_counter() - t_loop

        # Phase 4: Post-MILP All-In Focus (80% MILP winners weighted by fabric share + 20% close runner-ups)
        if elapsed_loop >= phase4_start_sec:
            if not live_milp_shares:
                _emit_live("phase_4", "Pha 4: Dồn lực tối đa vào sơ đồ chốt (Post-MILP)", jobs_done, len(active_futs), force_eval=True)
            return _pick_focused_basis_job(done_rts, prices, lp_res.x, lp_obj, in_phase3=True, in_phase4=True, elapsed_loop=elapsed_loop)

        # Phase 3: Multi-Generation Island Waves (Top-3 Diverse Archive + `dress()` + `--stitch` Crossover)
        if elapsed_loop > phase3_start_sec:
            return _pick_focused_basis_job(done_rts, prices, lp_res.x, lp_obj, in_phase3=True, in_phase4=False, elapsed_loop=elapsed_loop)

        # Phase 2: Adaptive LP Shadow-Price Column Generation + `unseen_hope`
        choice: tuple[float, tuple[int, ...], tuple[tuple[str, int], ...]] | None = None
        for v in universe_vecs:
            rt = vec_to_rt_all[v]
            if busy_count[rt] > 0:
                continue
            n_r = runs_count.get(rt, 0)
            if rt in pool_best:
                length_est = float(pool_best[rt]["length_mm"])
                hope = 0.02 / ((1 + n_r) ** 0.6)
            else:
                p_ab = _parts_vec(v)
                if p_ab is None:
                    continue
                length_est = p_ab[0]
                hope = _unseen_hope(v)
            if length_est * 0.97 > limit_mm:
                continue
            worth = float(np.dot(prices, v))
            score = (length_est - worth) / max(worth, 1.0) - hope
            if choice is None or (score, v) < (choice[0], choice[1]):
                choice = (score, v, rt)

        # On wide clusters (>= 16T), avoid burning dozens of threads on poor high-reduced-cost mixes (> +1.5%):
        # once all genuinely promising candidates are busy, divert spare threads to Top-K basis contenders!
        min_explore_floor = min(len(universe_vecs), max(40, len(queue_vecs) + 6))
        if choice is None or (is_wide_cluster and choice[0] > 0.015 and len(pool_best) >= min_explore_floor):
            return _pick_focused_basis_job(done_rts, prices, lp_res.x, lp_obj, in_phase3=False, in_phase4=False, elapsed_loop=elapsed_loop)

        _, v_ch, chosen_rt = choice
        n_r = runs_count.get(chosen_rt, 0)
        n_pcs = _vec_pieces(v_ch)
        if is_wide_cluster:
            # Keep Phase 2 screening probes crisp so all 68T enter Phase 3 deep waves right on schedule!
            p2_max = min(max(6.5, 0.12 * search_budget), 16.0)
            t_cap_p2 = min(_left() - 2.0, max(2.0, phase3_start_sec - elapsed_loop + 3.0), p2_max)
        else:
            t_cap_p2 = _left() - 0.3
        t_job = min(
            max(1.5, t_cap_p2),
            max(2.0, base_t * 1.3) * max(0.6, n_pcs / 50.0) * (1.0 + 0.35 * n_r),
        )
        if t_job < 1.2:
            return None
        if chosen_rt in pool_best:
            if n_r % 3 != 0:
                return chosen_rt, t_job, [pool_best[chosen_rt]["placements"]], 0.0015, "fast_fail"
            return chosen_rt, t_job, None, None, "fast_fail"
        p_ab = _parts_vec(v_ch)
        if p_ab is None or _probing(v_ch):
            if p_ab is not None:
                k_v = _kind(v_ch)
                probes_map[k_v] = probes_map.get(k_v, 0) + 1
                expected_map[chosen_rt] = p_ab[0]
            return chosen_rt, t_job, None, None, "fast_fail"
        a_rt, b_rt = vec_to_rt_all[p_ab[1]], vec_to_rt_all[p_ab[2]]
        return chosen_rt, t_job, [pool_best[a_rt]["placements"], pool_best[b_rt]["placements"]], 0.0015, "fast_fail"

    active_futs: dict[Any, tuple[tuple[str, int], ...]] = {}
    pool_exec = ThreadPoolExecutor(max_workers=max(1, total_slots))
    try:
        while True:
            while len(active_futs) < total_slots and not _stopped():
                if not init_queue_vecs and (fast_test_mode or _left() <= 1.6):
                    break
                nxt = _pick_next_job()
                if nxt is None:
                    break
                rt, t_job, st_blocks, ws_val, prof_name = nxt
                seed_seq += 1
                busy_count[rt] += 1
                fut = pool_exec.submit(
                    nest_one_marker_direct,
                    inp,
                    inp_str,
                    pattern_hash,
                    dict(rt),
                    direction_mode,
                    t_job,
                    1,
                    seed_eff * 1000 + seed_seq,
                    piece_angles,
                    st_blocks,
                    "fast",
                    use_cache,
                    cluster_ex,
                    orch_client,
                    prof_name,
                    "on",
                    min_gap_mm,
                    ws_val,
                    None,
                )
                active_futs[fut] = rt

            if not active_futs:
                break

            wait_timeout = 0.5 if stop_event is not None else None
            done_set, _ = wait(active_futs.keys(), timeout=wait_timeout, return_when=FIRST_COMPLETED)
            if _stopped() and all(rt in pool_best and _fits_rt(rt) for rt in ones_rts):
                # User requested early stop & we already have a complete valid plan pool!
                break

            improved_any = False
            for fut in done_set:
                rt = active_futs.pop(fut)
                busy_count[rt] = max(0, busy_count[rt] - 1)
                runs_count[rt] = runs_count.get(rt, 0) + 1
                jobs_done += 1
                try:
                    res = fut.result()
                except Exception:
                    res = None
                if res is not None:
                    res_len = float(res["length_mm"])
                    if rt in expected_map:
                        e_val = expected_map.pop(rt)
                        v_r = rt_to_vec_all.get(rt)
                        if v_r is not None and e_val > 1e-6:
                            gain_map.setdefault(_kind(v_r), []).append((e_val - res_len) / e_val)
                    if _record_result(rt, res):
                        improved_any = True

            # Compute phase & smooth percentage (10% -> 88%) and push lightweight live observer snapshot
            el_loop = time.perf_counter() - t_loop
            if init_queue_vecs:
                p_code = "phase_1"
                p_label = "Pha 1: Phối cỡ ngắn (1–3 bộ)"
            elif el_loop >= phase4_start_sec:
                p_code = "phase_4"
                p_label = "Pha 4: Dồn lực tối đa vào sơ đồ chốt (Post-MILP)"
            elif el_loop > phase3_start_sec:
                p_code = "phase_3"
                p_label = "Pha 3: Sóng tiến hóa (Archive + Mượn khuôn + Lai ghép)"
            else:
                p_code = "phase_2"
                p_label = "Pha 2: Định giá LP & Mở rộng phối cỡ"
            pct_now = min(88, max(10, int(10 + 78 * min(1.0, el_loop / max(search_budget, 1.0)))))
            best_eff_txt = (
                f" · Tốt nhất: {live_best_state['best_efficiency_pct']:.2f}% ({live_best_state['best_fabric_m']:.2f} m)"
                if live_best_state["best_efficiency_pct"] is not None
                else ""
            )
            _emit(
                "phase_a" if p_code == "phase_1" else ("phase_c" if p_code in ("phase_3", "phase_4") else "phase_b"),
                pct_now,
                f"{p_label} ({len(pool_best)} phối cỡ · {jobs_done} lượt){best_eff_txt}",
            )
            _emit_live(
                p_code,
                p_label,
                jobs_done,
                len(active_futs),
                force_eval=(improved_any and live_best_state["best_efficiency_pct"] is None),
            )
    finally:
        pool_exec.shutdown(wait=not _stopped(), cancel_futures=True)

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

    # LP-price pre-MILP filter: keep all D 1-set feasibility mixes + top reduced-cost mixes so HiGHS MILP solves fast!
    milp_keep_limit = max(45, D + 24)
    if len(valid_rt_list) > milp_keep_limit:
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
            # 3. Fill remaining slots up to milp_keep_limit strictly by best LP reduced-cost ratio!
            seen_k = set(keep_set)
            rest_idxs = sorted(
                (i for i in range(len(valid_rt_list)) if i not in seen_k),
                key=lambda i: ratios_lp[i],
            )
            keep_set.extend(rest_idxs[: max(0, milp_keep_limit - len(keep_set))])
            valid_rt_list = [valid_rt_list[i] for i in keep_set]
            valid_vecs = [valid_vecs[i] for i in keep_set]
            valid_lengths = [valid_lengths[i] for i in keep_set]

    # ------------------------------------------------------------------
    # FINAL MILP: 3 Distinct Valid Cutting Plan Strategies
    # ------------------------------------------------------------------
    _emit("phase_c", 90, f"Đang chọn 3 phương án tối ưu (HiGHS MILP) từ {len(valid_rt_list)} sơ đồ...")
    _emit_live("milp", "Đang chốt 3 phương án tối ưu (MILP)", jobs_done, 0, force_eval=True)
    K = len(valid_rt_list)
    L_arr = np.array(valid_lengths, dtype=np.float64)
    ones_y = np.ones(K, dtype=np.float64)

    # Plan 1: Pure Fabric Efficiency (`marker_penalty_mm = 2.0`, matching `manh_nhat/short_mix.py`,
    # plus zero-loss <= 5 mm tie-break to remove redundant marker splits)
    sol1 = _solve_milp_instance(
        sizes,
        ord_vec,
        valid_vecs,
        valid_lengths,
        cost_p=L_arr,
        cost_y=2.0 * ones_y,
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
            time_limit=0.6,
            mip_rel_gap=1e-3,
        )
        if tie_sol is not None and tie_sol[2] < m1:
            sol1 = tie_sol
            plies1, f_opt, m1 = sol1

    sig1 = tuple(plies1)
    sup1 = frozenset(k for k, p in enumerate(plies1) if p > 0)

    # Plan 2: Balanced Pareto (minimum possible fabric with strictly fewer markers than Plan 1!)
    sol2 = None
    if m1 > 1:
        cand = _solve_milp_instance(
            sizes,
            ord_vec,
            valid_vecs,
            valid_lengths,
            cost_p=L_arr,
            cost_y=2.0 * ones_y,
            max_markers=m1 - 1,
            time_limit=0.7,
            mip_rel_gap=1e-3,
        )
        if cand is not None and tuple(cand[0]) != sig1:
            sol2 = cand

    if sol2 is None:
        sol2 = _solve_milp_instance(
            sizes,
            ord_vec,
            valid_vecs,
            valid_lengths,
            cost_p=L_arr,
            cost_y=(0.01 * f_opt) * ones_y,
            excluded_marker_sets=[sup1],
            time_limit=0.7,
            mip_rel_gap=1e-3,
        )

    # Plan 3: Minimal Markers (Good Efficiency)
    used_sigs = {sig1}
    used_sups = [sup1]
    if sol2 is not None:
        used_sigs.add(tuple(sol2[0]))
        used_sups.append(frozenset(k for k, p in enumerate(sol2[0]) if p > 0))

    sol3 = None
    tiny_fab_weight = (1e-6 / max(f_opt, 1.0)) * L_arr
    for bound_mult in (1.04, 1.12, None):
        max_f = f_opt * bound_mult if bound_mult is not None else None
        cand = _solve_milp_instance(
            sizes,
            ord_vec,
            valid_vecs,
            valid_lengths,
            cost_p=tiny_fab_weight,
            cost_y=ones_y,
            max_fabric=max_f,
            time_limit=0.6,
            mip_rel_gap=1e-3,
        )
        if cand is not None and tuple(cand[0]) not in used_sigs:
            sol3 = cand
            break

    if sol3 is None:
        for bound_mult in (1.08, None):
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
                time_limit=0.6,
                mip_rel_gap=1e-3,
            )
            if cand is not None and tuple(cand[0]) not in used_sigs:
                sol3 = cand
                break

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

    best_nested: dict[tuple[tuple[str, int], ...], dict[str, Any]] = dict(pool_best)

    # Order the 3 plans in clean Pareto roles
    scored_sols = []
    for plan_key, title, subtitle, (plies, _, _) in raw_plans:
        fab = sum(float(best_nested[valid_rt_list[k]]["length_mm"]) * p for k, p in enumerate(plies) if p > 0)
        n_m = sum(1 for p in plies if p > 0)
        scored_sols.append((fab, n_m, plies))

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
            min_gap_mm=min_gap_mm,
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
            "min_gap_mm": min_gap_mm,
            "piece_angles": dict(piece_angles) if (direction_mode == "free_180" and piece_angles) else {},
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
    min_gap_mm: float = 0.0,
) -> dict[str, Any]:
    """Secondary Feature (Section 1.3): Single-Marker Nesting by User or Suggested Ratio."""
    t0 = time.perf_counter()
    min_gap_mm = max(0.0, float(min_gap_mm or 0.0))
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
        min_gap_mm=min_gap_mm,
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
                min_gap_mm=min_gap_mm,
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
        min_gap_mm=min_gap_mm,
    )
    elapsed = time.perf_counter() - t0
    return {
        "mode": mode,
        "direction_mode": direction_mode,
        "min_gap_mm": min_gap_mm,
        "piece_angles": dict(piece_angles) if (direction_mode == "free_180" and piece_angles) else {},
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
