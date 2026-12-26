#!/usr/bin/env python3
"""IT Hackathon 2026 Finals — Two-Level Cut Order Planner (Ray-Corridor Beam DP + Seam-Zipping).

4-Step Closed-Loop Architecture:
  1. Local Base Atom Nesting: solves 4-6 compact local markers (3-6 sets, ~60-115 pcs)
     along the order ray via `finals-nest` (Fast LBF + AVX2 NFP180 + LP2) to get ultra-dense
     (85-90%) base blocks and measure the dataset's true empirical efficiency curve.
  2. Layered Ray-Corridor Beam DP (Round 1, ~15 ms): searches exact order decompositions
     `sum p_k * r_k == order` over base atoms + composite super-blocks `R = A + B` (and `A+B+C`)
     using GCD reduction, strategic ply breakpoints, 1-step exact closure, and A* lower bounds.
     Selects only the top 5-6 composite markers that actually matter!
  3. Bottom-Up Seam-Zipping (`finals-nest --stitch A B`): constructs DP-selected large markers
     directly from cached base layouts (0.0s LBF, starting at 85-90% density), zipping internal
     seams with Sparrow GLS + exact 2-DOF LP2. Handles `max_table_len` feedback automatically.
  4. Exact Real-Length Beam DP (Round 2, ~10 ms) + Weighted / Stagnation-Stop Polish + Hard
     Validation (`validator.py`): picks >= 3 distinct valid plans on 100% real measured lengths,
     selecting the highest overall utilization (<= 1 cm fabric ties broken by fewest independent spreads).
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass
import json
import math
import time
from typing import Any, Callable

from executor import HttpClusterExecutor, LocalExecutor, MarkerExecutor, MarkerJob, MarkerResult
from validator import _poly_area, validate_cutting_plan


def _ratio_key(ratio: dict[str, int]) -> tuple[tuple[str, int], ...]:
    return tuple(sorted((k, int(v)) for k, v in ratio.items() if int(v) > 0))


def _ratio_dict(rk: tuple[tuple[str, int], ...]) -> dict[str, int]:
    return {k: v for k, v in rk}


def _add_rks(*rks: tuple[tuple[str, int], ...]) -> tuple[tuple[str, int], ...]:
    acc: dict[str, int] = defaultdict(int)
    for rk in rks:
        for s, c in rk:
            acc[s] += c
    return _ratio_key(acc)


def _divisors(n: int) -> list[int]:
    if n <= 0:
        return []
    small, large = [], []
    r = int(math.isqrt(n))
    for d in range(1, r + 1):
        if n % d == 0:
            small.append(d)
            if d * d != n:
                large.append(n // d)
    return small + large[::-1]


def _gcd_list(vals: list[int]) -> int:
    g = 0
    for v in vals:
        g = math.gcd(g, v)
    return g


def _split_plies(total_plies: int, max_plies: int | None) -> list[int]:
    if total_plies <= 0:
        return []
    if max_plies is None or total_plies <= max_plies:
        return [total_plies]
    full = total_plies // max_plies
    rem = total_plies % max_plies
    out = [max_plies] * full
    if rem > 0:
        out.append(rem)
    return out


@dataclass
class PlanSpec:
    name: str
    strategy: str
    markers: list[tuple[dict[str, int], int]]
    max_plies_cap: int | None = None

    def canonical_sig(self) -> tuple[tuple[tuple[tuple[str, int], ...], int], ...]:
        agg: dict[tuple[tuple[str, int], ...], int] = defaultdict(int)
        for r, p in self.markers:
            agg[_ratio_key(r)] += int(p)
        return tuple(sorted((rk, p) for rk, p in agg.items() if p > 0))

    def normalized(self) -> "PlanSpec":
        agg: dict[tuple[tuple[str, int], ...], int] = defaultdict(int)
        for r, p in self.markers:
            if p > 0:
                rk = _ratio_key(r)
                if rk:
                    agg[rk] += int(p)
        items = [(_ratio_dict(rk), p) for rk, p in agg.items()]
        items.sort(key=lambda x: (-x[1] * sum(x[0].values()), -sum(x[0].values()), sorted(x[0].items())))
        return PlanSpec(self.name, self.strategy, items, self.max_plies_cap)


class DatasetStats:
    def __init__(self, inp: dict[str, Any]) -> None:
        self.W = float(inp["W"])
        self.order: dict[str, int] = {str(k): int(v) for k, v in inp["order"].items() if int(v) > 0}
        self.sizes: list[str] = sorted(self.order.keys())
        self.area_by_size: dict[str, float] = defaultdict(float)
        self.pcs_by_size: dict[str, int] = defaultdict(int)
        self.max_piece_x_by_size: dict[str, float] = defaultdict(float)

        for p in inp["pieces"]:
            sz = str(p["size"])
            if sz not in self.order:
                continue
            qty = int(p["quantity"])
            verts = p["vertices"]
            self.area_by_size[sz] += _poly_area(verts) * qty
            self.pcs_by_size[sz] += qty
            xs = [v[0] for v in verts]
            self.max_piece_x_by_size[sz] = max(self.max_piece_x_by_size[sz], max(xs) - min(xs))

        self.total_units = sum(self.order.values())
        self.total_area = sum(self.area_by_size[s] * q for s, q in self.order.items())
        self.avg_pcs_per_set = sum(self.pcs_by_size[s] * q for s, q in self.order.items()) / max(1, self.total_units)
        self.est_util = 0.84
        self.len_by_size_mm: dict[str, float] = {
            s: max(self.area_by_size[s] / (self.W * self.est_util), self.max_piece_x_by_size[s])
            for s in self.sizes
        }

    def est_len_mm(self, ratio: dict[str, int], util_override: float | None = None) -> float:
        area = sum(self.area_by_size[s] * c for s, c in ratio.items() if c > 0)
        if area <= 0:
            return 0.0
        u = util_override if util_override is not None else self.est_util
        min_x = max((self.max_piece_x_by_size[s] for s, c in ratio.items() if c > 0), default=0.0)
        n_sets = sum(ratio.values())
        edge_factor = 1.0 + (0.038 / max(1.0, float(n_sets)))
        return max(min_x, (area / (self.W * u)) * edge_factor)

    def marker_pieces(self, ratio: dict[str, int]) -> int:
        return sum(self.pcs_by_size[s] * c for s, c in ratio.items() if c > 0)

    def fits_limits(
        self,
        ratio: dict[str, int],
        cap_sets: int,
        len_cap_mm: float | None,
        max_pieces_soft: int = 340,
    ) -> bool:
        n_sets = sum(ratio.values())
        if n_sets <= 0 or n_sets > cap_sets:
            return False
        if self.marker_pieces(ratio) > max_pieces_soft and n_sets > 1:
            return False
        if len_cap_mm is not None and self.est_len_mm(ratio) > len_cap_mm:
            return False
        return True


def _verify_decomp(order: dict[str, int], markers: list[tuple[dict[str, int], int]]) -> bool:
    got: dict[str, int] = defaultdict(int)
    for r, p in markers:
        if p <= 0 or sum(r.values()) <= 0:
            return False
        for s, c in r.items():
            if c < 0:
                return False
            got[s] += c * p
    return all(got.get(s, 0) == q for s, q in order.items()) and all(
        order.get(s, 0) == q for s, q in got.items() if q > 0
    )


def _greedy_finish(
    stats: DatasetStats,
    rem: dict[str, int],
    cap_sets: int,
    len_cap_mm: float | None,
    ply_align: int | None = None,
    prefer_max_plies: int | None = None,
) -> list[tuple[dict[str, int], int]]:
    rem = {s: int(q) for s, q in rem.items() if int(q) > 0}
    out: list[tuple[dict[str, int], int]] = []
    while rem:
        sizes = sorted(rem.keys(), key=lambda s: -rem[s])
        total_rem = sum(rem.values())
        g = _gcd_list(list(rem.values()))

        best_single = None
        for d in _divisors(g):
            p = g // d
            r = {s: rem[s] // p for s in sizes}
            if stats.fits_limits(r, cap_sets, len_cap_mm):
                if best_single is None or sum(r.values()) > sum(best_single[0].values()):
                    best_single = (r, p)
        if best_single is not None:
            out.append(best_single)
            break

        target_sets = min(cap_sets, total_rem)
        if len_cap_mm is not None:
            avg_l = sum(stats.len_by_size_mm[s] * rem[s] for s in sizes) / total_rem
            target_sets = min(target_sets, max(1, int(len_cap_mm / max(1.0, avg_l))))
        max_pcs_sets = max(1, int(300 // max(1.0, stats.avg_pcs_per_set)))
        target_sets = min(target_sets, max_pcs_sets)

        raw = {s: rem[s] * target_sets / total_rem for s in sizes}
        r = {s: int(math.floor(raw[s])) for s in sizes}
        if sum(r.values()) == 0:
            r[sizes[0]] = 1
        for s in sorted(sizes, key=lambda s: -(raw[s] - r[s])):
            if sum(r.values()) >= target_sets:
                break
            cand = dict(r)
            cand[s] += 1
            if cand[s] <= rem[s] and stats.fits_limits(cand, cap_sets, len_cap_mm):
                r = cand

        while sum(r.values()) > 1 and not stats.fits_limits(r, cap_sets, len_cap_mm):
            drop_s = max((s for s, c in r.items() if c > 0), key=lambda s: (r[s] / max(1, rem[s]), stats.len_by_size_mm[s]))
            r[drop_s] -= 1
        r = {s: c for s, c in r.items() if c > 0}
        if not r:
            s0 = min(sizes, key=lambda s: stats.len_by_size_mm[s])
            r = {s0: 1}

        p_max = min(rem[s] // r[s] for s in r)
        p = p_max
        if ply_align and ply_align > 1 and p >= ply_align:
            p = (p // ply_align) * ply_align
        elif prefer_max_plies and p > prefer_max_plies:
            mult = (p // prefer_max_plies) * prefer_max_plies
            if mult >= 0.7 * p:
                p = mult

        out.append((r, p))
        for s, c in r.items():
            rem[s] -= c * p
        rem = {s: q for s, q in rem.items() if q > 0}
    return out


def _search_two_marker_plans(
    stats: DatasetStats,
    cap_sets: int,
    len_cap_mm: float | None,
) -> list[PlanSpec]:
    order = stats.order
    sizes = stats.sizes
    found: list[PlanSpec] = []
    seen: set = set()

    if len(sizes) == 1:
        sz = sizes[0]
        N = order[sz]
        for k in sorted(_divisors(N), reverse=True):
            r = {sz: k}
            if stats.fits_limits(r, cap_sets, len_cap_mm):
                p = N // k
                ps = PlanSpec(f"1-Sơ đồ ({k} bộ × {p} lớp)", "single_exact", [(r, p)]).normalized()
                if ps.canonical_sig() not in seen:
                    seen.add(ps.canonical_sig())
                    found.append(ps)
        max_k = min(cap_sets, N)
        while max_k > 1 and not stats.fits_limits({sz: max_k}, cap_sets, len_cap_mm):
            max_k -= 1
        for k1 in range(max_k, max(1, max_k - 8), -1):
            p1_max = N // k1
            for p1 in (p1_max, max(1, p1_max - 1), max(1, p1_max - 2)):
                rem_n = N - k1 * p1
                if rem_n <= 0:
                    continue
                for d in _divisors(rem_n):
                    k2 = rem_n // d
                    if 1 <= k2 <= max_k and k2 != k1:
                        ps = PlanSpec(f"2-Sơ đồ ({k1}×{p1} + {k2}×{d})", "two_marker", [({sz: k1}, p1), ({sz: k2}, d)]).normalized()
                        if ps.canonical_sig() not in seen:
                            seen.add(ps.canonical_sig())
                            found.append(ps)
        return found

    g_all = _gcd_list(list(order.values()))
    max_o = max(order.values())
    cand_p1: set[int] = set()
    step = g_all if g_all >= 5 else 1
    for p1 in range(step, max_o + 1, step):
        cand_p1.add(p1)
    for o in order.values():
        for k in range(1, min(cap_sets, o) + 1):
            q = o // k
            if q >= 1:
                cand_p1.add(q)
                if q > 1:
                    cand_p1.add(q - 1)

    for p1 in sorted(cand_p1, reverse=True):
        r1_max = {s: order[s] // p1 for s in sizes}
        if sum(r1_max.values()) == 0:
            continue
        r1_cands: list[dict[str, int]] = []
        if stats.fits_limits(r1_max, cap_sets, len_cap_mm):
            r1_cands.append({s: c for s, c in r1_max.items() if c > 0})
            for s_trim in sizes:
                if r1_max[s_trim] > 0 and sum(r1_max.values()) > 2:
                    r_alt = dict(r1_max)
                    r_alt[s_trim] -= 1
                    r_alt = {s: c for s, c in r_alt.items() if c > 0}
                    if r_alt:
                        r1_cands.append(r_alt)
        else:
            tot_m = sum(r1_max.values())
            for tgt in (cap_sets, max(2, cap_sets - 1)):
                raw = {s: r1_max[s] * tgt / tot_m for s in sizes}
                r1 = {s: min(r1_max[s], int(math.floor(raw[s]))) for s in sizes}
                for s in sorted(sizes, key=lambda x: -(raw[x] - r1[x])):
                    if sum(r1.values()) >= tgt:
                        break
                    if r1[s] + 1 <= r1_max[s]:
                        cand = dict(r1)
                        cand[s] += 1
                        if stats.fits_limits(cand, cap_sets, len_cap_mm):
                            r1 = cand
                while sum(r1.values()) > 1 and not stats.fits_limits(r1, cap_sets, len_cap_mm):
                    ds = max((s for s, c in r1.items() if c > 0), key=lambda s: stats.len_by_size_mm[s])
                    r1[ds] -= 1
                r1 = {s: c for s, c in r1.items() if c > 0}
                if r1 and stats.fits_limits(r1, cap_sets, len_cap_mm):
                    r1_cands.append(r1)

        for r1 in r1_cands:
            rem = {s: order[s] - r1.get(s, 0) * p1 for s in sizes}
            rem = {s: q for s, q in rem.items() if q > 0}
            if not rem:
                ps = PlanSpec(f"1-Sơ đồ tối ưu ({sum(r1.values())} bộ)", "one_marker", [(r1, p1)]).normalized()
                if ps.canonical_sig() not in seen:
                    seen.add(ps.canonical_sig())
                    found.append(ps)
                continue
            g2 = _gcd_list(list(rem.values()))
            for d in _divisors(g2):
                p2 = g2 // d
                r2 = {s: rem[s] // p2 for s in rem}
                if stats.fits_limits(r2, cap_sets, len_cap_mm):
                    ps = PlanSpec(
                        f"2-Sơ đồ cân bằng ({sum(r1.values())}+{sum(r2.values())} bộ)",
                        "two_marker",
                        [(r1, p1), (r2, p2)],
                    ).normalized()
                    if ps.canonical_sig() not in seen:
                        seen.add(ps.canonical_sig())
                        found.append(ps)
    return found


def _heuristic_plan_score(
    stats: DatasetStats,
    plan: PlanSpec,
    max_plies: int | None,
) -> tuple[float, int, int]:
    tot_area = 0.0
    tot_est_fabric = 0.0
    spreads = 0
    for r, p in plan.markers:
        n_sets = sum(r.values())
        n_sz = len([c for c in r.values() if c > 0])
        size_mix_bonus = 0.008 * min(n_sz - 1, 3) / 3.0 if len(stats.sizes) > 1 else 0.0
        pcs = stats.marker_pieces(r)
        complexity_pen = max(0.0, (pcs - 220) / 1000.0) * 0.012
        pred_util = min(0.92, 0.885 + size_mix_bonus - (0.045 / (n_sets + 0.35)) - complexity_pen)
        m_area = sum(stats.area_by_size[s] * c for s, c in r.items())
        tot_area += m_area * p
        tot_est_fabric += (m_area / pred_util) * p
        spreads += len(_split_plies(p, max_plies))
    pred_overall = (tot_area / tot_est_fabric) * 100.0 if tot_est_fabric > 0 else 0.0
    adj = pred_overall - 0.02 * len(plan.markers) - 0.005 * spreads
    return (adj, -spreads, -len(plan.markers))


def generate_candidate_plans(
    stats: DatasetStats,
    *,
    max_plies: int | None = None,
    max_sets: int | None = None,
    max_table_len: float | None = None,
    n_candidates: int = 6,
) -> list[PlanSpec]:
    """Fast mathematical candidate plan generator (used standalone and as seed pool for Beam DP)."""
    auto_max_sets = min(24, max(10, int(310 // max(1.0, stats.avg_pcs_per_set))))
    if max_table_len is not None:
        min_sz_len = min(stats.len_by_size_mm.values())
        auto_max_sets = min(auto_max_sets, max(1, int(max_table_len / max(1.0, min_sz_len)) + 1))
    cap_hi = min(max_sets, auto_max_sets) if max_sets is not None else auto_max_sets
    cap_hi = max(1, cap_hi)
    len_cap = (max_table_len * 0.985) if max_table_len is not None else None

    pool: dict[Any, PlanSpec] = {}

    def _add(ps: PlanSpec) -> None:
        ps = ps.normalized()
        if not _verify_decomp(stats.order, ps.markers):
            return
        if max_sets is not None and any(sum(r.values()) > max_sets for r, _ in ps.markers):
            return
        sig = ps.canonical_sig()
        if sig not in pool:
            pool[sig] = ps

    caps_to_try = sorted({
        cap_hi,
        max(1, int(round(cap_hi * 0.80))),
        max(1, int(round(cap_hi * 0.60))),
        max(1, min(cap_hi, 8)),
        max(1, min(cap_hi, 6)),
        max(1, min(cap_hi, 4)),
    }, reverse=True)

    for cap in caps_to_try:
        for ps in _search_two_marker_plans(stats, cap, len_cap):
            _add(ps)

    g_all = _gcd_list(list(stats.order.values()))
    for cap in caps_to_try:
        mk = _greedy_finish(stats, stats.order, cap, len_cap, prefer_max_plies=max_plies)
        _add(PlanSpec(f"Đa sơ đồ chuẩn (tối đa {cap} bộ)", "proportional", mk))
        if max_plies is not None:
            mk_sp = _greedy_finish(stats, stats.order, cap, len_cap, ply_align=max_plies)
            _add(PlanSpec(f"Ít bàn trải (căn {max_plies} lớp)", "min_spreads", mk_sp))
        elif g_all >= 5:
            mk_g = _greedy_finish(stats, stats.order, cap, len_cap, ply_align=g_all * 2)
            _add(PlanSpec(f"Chia lớp gọn (bội {g_all * 2})", "ply_aligned", mk_g))

    if len(pool) < 3:
        per_sz = []
        for s in stats.sizes:
            q = stats.order[s]
            k = min(cap_hi, q)
            if len_cap is not None:
                k = min(k, max(1, int(len_cap / max(1.0, stats.len_by_size_mm[s]))))
            while k > 1 and not stats.fits_limits({s: k}, cap_hi, len_cap):
                k -= 1
            if q // k > 0:
                per_sz.append(({s: k}, q // k))
            if q % k > 0:
                per_sz.append(({s: q % k}, 1))
        _add(PlanSpec("Tách từng cỡ độc lập", "per_size", per_sz))
        _add(PlanSpec("Đơn cỡ cơ bản (1 bộ/sơ đồ)", "unit_sets", [({s: 1}, q) for s, q in stats.order.items()]))

    all_plans = list(pool.values())
    scored = sorted(all_plans, key=lambda ps: _heuristic_plan_score(stats, ps, max_plies), reverse=True)

    selected: list[PlanSpec] = []
    sel_sigs: set = set()

    def _pick(ps: PlanSpec | None) -> None:
        if ps is None:
            return
        sig = ps.canonical_sig()
        if sig not in sel_sigs:
            selected.append(ps)
            sel_sigs.add(sig)

    for ps in scored[:2]:
        _pick(ps)
    by_spreads = sorted(
        all_plans,
        key=lambda ps: (
            sum(len(_split_plies(p, max_plies)) for _, p in ps.markers),
            len(ps.markers),
            -_heuristic_plan_score(stats, ps, max_plies)[0],
        ),
    )
    if by_spreads:
        _pick(by_spreads[0])
    compact_cap = max(2, min(8, int(cap_hi * 0.7)))
    compact_cands = [ps for ps in scored if max(sum(r.values()) for r, _ in ps.markers) <= compact_cap]
    if compact_cands:
        _pick(compact_cands[0])
    by_markers = sorted(all_plans, key=lambda ps: (len(ps.markers), -_heuristic_plan_score(stats, ps, max_plies)[0]))
    if by_markers:
        _pick(by_markers[0])
    for ps in scored:
        if len(selected) >= n_candidates:
            break
        _pick(ps)
    return selected


# ============================================================================
# Two-Level Ray-Corridor Beam DP + Bottom-Up Local-Block Seam-Zipping Engine
# ============================================================================

def _build_base_atoms(
    stats: DatasetStats,
    cap_sets: int,
    len_cap_mm: float | None,
    max_atoms: int = 6,
) -> list[tuple[tuple[str, int], ...]]:
    """Curate 4-6 compact local base atoms (~60-115 pcs) along the order ray.
    These converge to 85-90% density in 3-5s and serve as the DP building blocks for `--stitch`."""
    atoms: list[tuple[tuple[str, int], ...]] = []
    seen: set = set()

    def _add(r: dict[str, int]) -> None:
        r = {s: int(c) for s, c in r.items() if int(c) > 0}
        if not r:
            return
        if any(r[s] > stats.order[s] for s in r):
            return
        if not stats.fits_limits(r, cap_sets, len_cap_mm, max_pieces_soft=160):
            return
        rk = _ratio_key(r)
        if rk not in seen:
            seen.add(rk)
            atoms.append(rk)

    if len(stats.sizes) == 1:
        sz = stats.sizes[0]
        N = stats.order[sz]
        # Clean divisors & half-blocks so stitching 2x or 3x builds ultra-long markers!
        cands = [k for k in _divisors(N) if 2 <= k <= cap_sets]
        cands += [min(cap_sets, max(2, int(100 // max(1.0, stats.avg_pcs_per_set)))), 7, 11, 8, 6, 5, 4]
        for k in cands:
            if len(atoms) >= max_atoms:
                break
            _add({sz: k})
        if not atoms:
            _add({sz: 1})
        return atoms[:max_atoms]

    # Ideal local atom set count (~90-120 pieces -> 4-6 sets for 18-23 pcs/set)
    atom_hi = min(cap_sets, max(len(stats.sizes), int(120 // max(1.0, stats.avg_pcs_per_set))))
    # 1. Always try the 1-of-each-size balanced atom (proven 84.7-89.6% in 4-5s!)
    _add({s: 1 for s in stats.sizes})

    # 2. Proportional ray atoms at k = atom_hi, atom_hi - 1, ..., 3
    for k in range(atom_hi, 1, -1):
        raw = {s: stats.order[s] * k / stats.total_units for s in stats.sizes}
        r = {s: int(math.floor(raw[s])) for s in stats.sizes}
        if sum(r.values()) == 0:
            r[max(stats.sizes, key=lambda s: stats.order[s])] = 1
        for s in sorted(stats.sizes, key=lambda s: -(raw[s] - r[s])):
            if sum(r.values()) >= k:
                break
            if r[s] + 1 <= stats.order[s]:
                r[s] += 1
        _add(r)
        # Add one slightly shifted neighbor (boosts next-highest fractional size) so A+B hits exact order ratios!
        if len(atoms) < max_atoms and k >= 4:
            r_alt = dict(r)
            s_hi = max(stats.sizes, key=lambda s: r_alt.get(s, 0) / max(1e-9, raw[s]))
            s_lo = min(stats.sizes, key=lambda s: r_alt.get(s, 0) / max(1e-9, raw[s]))
            if s_hi != s_lo and r_alt.get(s_hi, 0) > 1 and r_alt.get(s_lo, 0) + 1 <= stats.order[s_lo]:
                r_alt[s_hi] -= 1
                r_alt[s_lo] = r_alt.get(s_lo, 0) + 1
                _add(r_alt)
        if len(atoms) >= max_atoms:
            break

    # Guarantee every size appears in at least one atom even for extreme tight table limits
    if not atoms:
        for s in stats.sizes:
            _add({s: 1})
    return atoms[:max_atoms]


def _build_composite_dict_and_recipes(
    stats: DatasetStats,
    base_rks: list[tuple[tuple[str, int], ...]],
    cache: dict[tuple[tuple[str, int], ...], MarkerResult],
    cap_sets: int,
    len_cap_mm: float | None,
) -> tuple[list[tuple[tuple[str, int], ...]], dict[tuple[tuple[str, int], ...], list[tuple[tuple[str, int], ...]]]]:
    """Build composite super-blocks `R = A + B` (and `A + B + C`) from cached base atoms
    plus exact 2-marker complements, recording the best stitch recipe `recipes[R]`."""
    dict_set: set[tuple[tuple[str, int], ...]] = set(base_rks) | set(cache.keys())
    recipes: dict[tuple[tuple[str, int], ...], list[tuple[tuple[str, int], ...]]] = {}

    def _recipe_score(parts: list[tuple[tuple[str, int], ...]]) -> float:
        # Prefer fewer seams and higher average base-atom utilization
        avg_u = sum(cache[x].util_pct for x in parts if x in cache) / max(1, len(parts))
        return avg_u - 0.15 * (len(parts) - 1)

    def _consider_recipe(parts: list[tuple[tuple[str, int], ...]]) -> None:
        rk = _add_rks(*parts)
        rd = _ratio_dict(rk)
        if any(rd[s] > stats.order[s] for s in rd):
            return
        if not stats.fits_limits(rd, cap_sets, len_cap_mm, max_pieces_soft=320):
            return
        dict_set.add(rk)
        if rk not in recipes or _recipe_score(parts) > _recipe_score(recipes[rk]):
            recipes[rk] = parts

    # All 2-block sums A + B
    cached_bases = [rk for rk in base_rks if rk in cache]
    for i, a in enumerate(cached_bases):
        for b in cached_bases[i:]:
            _consider_recipe([a, b])

    # All 3-block sums A + B + C (especially strong for 4-set atoms -> 12 sets, and dev3 7+7+7=21!)
    for i, a in enumerate(cached_bases):
        for j in range(i, len(cached_bases)):
            b = cached_bases[j]
            ab_pcs = stats.marker_pieces(_ratio_dict(_add_rks(a, b)))
            if ab_pcs >= 260:
                continue
            for c in cached_bases[j:]:
                _consider_recipe([a, b, c])

    # Include high-value ratios from exact 1/2-marker plans so DP can always close cleanly!
    for cap in sorted({cap_sets, max(1, int(cap_sets * 0.75)), max(1, min(cap_sets, 8))}, reverse=True):
        for ps in _search_two_marker_plans(stats, cap, len_cap_mm)[:12]:
            for r, _ in ps.markers:
                rk = _ratio_key(r)
                if stats.fits_limits(r, cap_sets, len_cap_mm, max_pieces_soft=320):
                    dict_set.add(rk)

    # Prune dictionary to top ~32 most ray-aligned / useful ratios so Beam DP runs in ~15 ms
    order_vec = [stats.order[s] / stats.total_units for s in stats.sizes]

    def _dict_priority(rk: tuple[tuple[str, int], ...]) -> tuple[int, float]:
        rd = _ratio_dict(rk)
        n = sum(rd.values())
        in_cache = 1 if rk in cache else 0
        has_rec = 1 if rk in recipes else 0
        # Cosine similarity with order ray
        rvec = [rd.get(s, 0) / n for s in stats.sizes]
        dot_v = sum(a * b for a, b in zip(order_vec, rvec))
        n1 = math.sqrt(sum(a * a for a in order_vec))
        n2 = math.sqrt(sum(b * b for b in rvec))
        cos_sim = dot_v / max(1e-9, n1 * n2)
        return (in_cache * 2 + has_rec, cos_sim + 0.015 * min(n, 14))

    ordered_dict = sorted(dict_set, key=_dict_priority, reverse=True)[:36]
    # Always keep every cached marker in the dictionary!
    for rk in cache:
        if rk not in ordered_dict:
            ordered_dict.append(rk)
    return ordered_dict, recipes


def _beam_dp_plans(
    stats: DatasetStats,
    dict_rks: list[tuple[tuple[str, int], ...]],
    len_fn: Callable[[tuple[tuple[str, int], ...]], float],
    rho_ub: float,
    cap_sets: int,
    len_cap_mm: float | None,
    max_plies: int | None,
    *,
    only_dict_closure: bool = False,
    max_depth: int = 4,
    beam_width: int = 64,
    extra_seed_plans: list[PlanSpec] | None = None,
) -> list[tuple[float, int, PlanSpec]]:
    """Layered Ray-Corridor Beam DP over exact order remainders `u` (`d = 0..max_depth`).
    Returns sorted list of `(exact_cost_mm, independent_spreads, PlanSpec)`."""
    sizes = stats.sizes
    S = len(sizes)
    s_idx = {s: i for i, s in enumerate(sizes)}
    o_vec = tuple(stats.order[s] for s in sizes)
    zero = (0,) * S
    g_all = _gcd_list(list(o_vec))
    area_vec = tuple(stats.area_by_size[s] for s in sizes)
    inv_w_rho = 1.0 / max(1e-6, stats.W * rho_ub)

    # Precompute vector representations and lengths for dictionary ratios
    dict_set = set(dict_rks)
    r_entries: list[tuple[tuple[tuple[str, int], ...], tuple[int, ...], float]] = []
    for rk in dict_rks:
        l_mm = len_fn(rk)
        if not math.isfinite(l_mm) or l_mm <= 0.0:
            continue
        vec = tuple(dict(rk).get(s, 0) for s in sizes)
        if sum(vec) <= cap_sets and all(vec[i] <= o_vec[i] for i in range(S)):
            r_entries.append((rk, vec, l_mm))

    def _lb(u: tuple[int, ...]) -> float:
        return sum(area_vec[i] * u[i] for i in range(S)) * inv_w_rho

    completed: dict[Any, tuple[float, int, PlanSpec]] = {}

    def _record(markers_list: list[tuple[tuple[tuple[str, int], ...], int]], strategy: str = "beam_dp") -> None:
        ps = PlanSpec("Beam-DP tối ưu", strategy, [(_ratio_dict(rk), p) for rk, p in markers_list]).normalized()
        if not _verify_decomp(stats.order, ps.markers):
            return
        if any(sum(r.values()) > cap_sets for r, _ in ps.markers):
            return
        cost = 0.0
        sp = 0
        for r, p in ps.markers:
            rk = _ratio_key(r)
            if only_dict_closure and rk not in dict_set:
                return
            lm = len_fn(rk)
            if not math.isfinite(lm):
                return
            cost += lm * p
            sp += len(_split_plies(p, max_plies))
        sig = ps.canonical_sig()
        prev = completed.get(sig)
        if prev is None or cost < prev[0] - 1e-6:
            # Descriptive Vietnamese label
            n_mk = len(ps.markers)
            max_s = max(sum(r.values()) for r, _ in ps.markers)
            ps.name = f"Beam-DP ({n_mk} sơ đồ, tối đa {max_s} bộ)"
            completed[sig] = (cost, sp, ps)

    # Seed pool with exact 1/2-marker & greedy plans so Beam DP is strictly a superset!
    if extra_seed_plans:
        for ps in extra_seed_plans:
            _record([(_ratio_key(r), p) for r, p in ps.markers], strategy=ps.strategy)

    # Layer 0: full order
    # state u -> (cost_mm, spreads, chosen_tuple_of_(rk, p))
    beam: dict[tuple[int, ...], tuple[float, int, tuple[tuple[tuple[tuple[str, int], ...], int], ...]]] = {
        o_vec: (0.0, 0, ())
    }

    for depth in range(max_depth):
        if not beam:
            break
        next_layer: dict[tuple[int, ...], tuple[float, int, tuple]] = {}

        for u, (cost, sp, chosen) in beam.items():
            # 1-step exact closure check on remaining vector `u`
            g_u = _gcd_list([x for x in u if x > 0])
            if g_u > 0:
                for d in _divisors(g_u):
                    p_last = g_u // d
                    r_last_dict = {sizes[i]: u[i] // p_last for i in range(S) if u[i] > 0}
                    if sum(r_last_dict.values()) <= cap_sets:
                        rk_last = _ratio_key(r_last_dict)
                        if (not only_dict_closure) or (rk_last in dict_set):
                            if stats.fits_limits(r_last_dict, cap_sets, len_cap_mm, max_pieces_soft=340):
                                _record(list(chosen) + [(rk_last, p_last)])

            if depth == max_depth - 1:
                continue

            step_g = g_u if g_u >= 5 else (g_all if g_all >= 5 and all(x % g_all == 0 for x in u) else 1)

            for rk, rvec, l_mm in r_entries:
                # Compute max feasible plies for `rvec` inside `u`
                p_max = 10**9
                for i in range(S):
                    if rvec[i] > 0:
                        q = u[i] // rvec[i]
                        if q < p_max:
                            p_max = q
                if p_max <= 0:
                    continue

                # Strategic ply breakpoints (4-5 choices instead of 1..p_max!)
                p_cands: set[int] = {p_max}
                if step_g >= 1:
                    if p_max > step_g:
                        p_cands.add(p_max - step_g)
                    if p_max > 2 * step_g:
                        p_cands.add(p_max - 2 * step_g)
                    half = (p_max // 2 // step_g) * step_g
                    if half >= 1:
                        p_cands.add(half)
                if max_plies is not None and p_max >= max_plies:
                    aligned = (p_max // max_plies) * max_plies
                    if aligned >= 1:
                        p_cands.add(aligned)

                for p in p_cands:
                    u2 = tuple(u[i] - p * rvec[i] for i in range(S))
                    c2 = cost + p * l_mm
                    sp2 = sp + len(_split_plies(p, max_plies))
                    ch2 = chosen + ((rk, p),)
                    if u2 == zero:
                        _record(list(ch2))
                        continue
                    prev = next_layer.get(u2)
                    if prev is None or c2 < prev[0] - 1e-6 or (abs(c2 - prev[0]) <= 1e-6 and sp2 < prev[1]):
                        next_layer[u2] = (c2, sp2, ch2)

        if not next_layer:
            break

        # Prune to top `beam_width` states ranked by A* lower bound `cost + h(u2)`
        ranked = sorted(
            next_layer.items(),
            key=lambda kv: (kv[1][0] + _lb(kv[0]), kv[1][1], sum(kv[0])),
        )
        # Keep diversity across remaining non-zero size counts (`nnz`)
        kept: dict[tuple[int, ...], tuple[float, int, tuple]] = {}
        for u2, val in ranked[: beam_width * 3 // 4]:
            kept[u2] = val
        by_nnz: dict[int, int] = defaultdict(int)
        for u2, val in ranked[beam_width * 3 // 4 :]:
            if len(kept) >= beam_width:
                break
            nnz = sum(1 for x in u2 if x > 0)
            if by_nnz[nnz] < max(4, beam_width // 8):
                kept[u2] = val
                by_nnz[nnz] += 1
        beam = kept

    # Return completed plans sorted by exact fabric length, tie-broken by independent spreads
    out = sorted(completed.values(), key=lambda x: (x[0], x[1], len(x[2].markers)))
    return out


def _assemble_output_json(
    plan: PlanSpec,
    cache: dict[tuple[tuple[str, int], ...], MarkerResult],
    max_plies: int | None,
) -> dict[str, Any]:
    markers_out = []
    placements_out = []
    for mid, (ratio, total_plies) in enumerate(plan.markers, start=1):
        rk = _ratio_key(ratio)
        res = cache[rk]
        spreads = _split_plies(total_plies, max_plies)
        markers_out.append({"marker_id": mid, "spreads": spreads})
        for pl in res.placements:
            placements_out.append({
                "marker_id": mid,
                "set_id": pl["set_id"],
                "size": pl["size"],
                "piece_id": pl["piece_id"],
                "vertices": pl["vertices"],
            })
    return {"markers": markers_out, "placements": placements_out}


def _plan_util_from_cache(
    stats: DatasetStats,
    plan: PlanSpec,
    cache: dict[tuple[tuple[str, int], ...], MarkerResult],
) -> tuple[float, float, float]:
    tot_piece_area = 0.0
    tot_fabric_mm = 0.0
    max_len = 0.0
    for r, p in plan.markers:
        res = cache[_ratio_key(r)]
        tot_piece_area += res.piece_area_mm2 * p
        tot_fabric_mm += res.length_mm * p
        max_len = max(max_len, res.length_mm)
    util = (tot_piece_area / (tot_fabric_mm * stats.W)) * 100.0 if tot_fabric_mm > 0 else 0.0
    return util, tot_fabric_mm / 1000.0, max_len


def solve_cutting_plan(
    inp: dict[str, Any],
    *,
    mode: str = "free_180",
    max_plies: int | None = None,
    max_sets: int | None = None,
    max_table_len: float | None = None,
    piece_angles: dict[str, int] | None = None,
    executor: MarkerExecutor | None = None,
    coarse_sec: float = 3.5,
    polish_budget_sec: float = 16.0,
    stale_limit_sec: float | None = None,
    n_candidates: int = 5,
    seed: int = 1,
    progress_cb: Any = None,
) -> dict[str, Any]:
    """Full Two-Level Ray-Corridor Beam DP + Bottom-Up Seam-Zipping Cut Order Planner.
    When `stale_limit_sec` is set (e.g. `60.0`), continues polishing dominant markers until
    `stale_limit_sec` elapses with no > 1 cm overall fabric improvement."""
    t0 = time.perf_counter()
    if executor is None:
        executor = LocalExecutor(max_concurrent=2, threads_per_job=2)
    stats = DatasetStats(inp)

    def _emit(stage: str, msg: str, extra: dict[str, Any] | None = None) -> None:
        if progress_cb:
            progress_cb({"stage": stage, "message": msg, "elapsed_sec": round(time.perf_counter() - t0, 2), **(extra or {})})

    auto_max_sets = min(24, max(10, int(310 // max(1.0, stats.avg_pcs_per_set))))
    if max_table_len is not None:
        min_sz_len = min(stats.len_by_size_mm.values())
        auto_max_sets = min(auto_max_sets, max(1, int(max_table_len / max(1.0, min_sz_len)) + 1))
    cap_hi = max(1, min(max_sets, auto_max_sets) if max_sets is not None else auto_max_sets)
    len_cap = (max_table_len * 0.985) if max_table_len is not None else None

    cache: dict[tuple[tuple[str, int], ...], MarkerResult] = {}
    overflow_bad: set[tuple[tuple[str, int], ...]] = set()
    recipes: dict[tuple[tuple[str, int], ...], list[tuple[tuple[str, int], ...]]] = {}

    def _nest_rks(
        rks: list[tuple[tuple[str, int], ...]],
        base_time: float,
        run_seed: int,
        use_stitch: bool = True,
        threads_override: int = 0,
        stage_label: str = "nest",
    ) -> None:
        jobs: list[MarkerJob] = []
        for idx, rk in enumerate(rks):
            rd = _ratio_dict(rk)
            pcs = stats.marker_pieces(rd)
            s_blocks = None
            if use_stitch and rk in recipes and all(sub in cache for sub in recipes[rk]):
                s_blocks = [cache[sub].placements for sub in recipes[rk]]
            t_j = max(1.8, base_time * min(1.5, max(0.75, pcs / 115.0)))
            jobs.append(MarkerJob(
                job_key=json.dumps(rd, sort_keys=True),
                ratio=rd,
                mode=mode,
                time_sec=t_j,
                threads=threads_override,
                seed=run_seed + idx * 29,
                piece_angles=piece_angles,
                stitch_blocks=s_blocks,
                stale_sec=max(2.5, t_j * 0.45) if t_j >= 6.0 else None,
            ))
        if not jobs:
            return
        _emit(stage_label, f"Giác {len(jobs)} sơ đồ ({stage_label})", {"n_markers": len(jobs)})
        for res in executor.run_batch(inp, jobs):
            rk = _ratio_key(res.ratio)
            if rk not in cache or res.length_mm < cache[rk].length_mm:
                cache[rk] = res

    # --- Step 1: Curate & nest Local Base Atoms (3-6 sets, ~60-115 pcs) ---
    base_rks = _build_base_atoms(stats, cap_hi, len_cap, max_atoms=6)
    _nest_rks(base_rks, max(coarse_sec, 3.0), seed, use_stitch=False, stage_label="base_atoms")

    # Calibrate dataset's real empirical utilization from solved base atoms!
    valid_base_utils = [cache[rk].util_pct / 100.0 for rk in base_rks if rk in cache]
    emp_util = max(0.65, sum(valid_base_utils) / len(valid_base_utils)) if valid_base_utils else stats.est_util
    rho_ub = min(0.96, (max(valid_base_utils) if valid_base_utils else emp_util) + 0.025)
    stats.est_util = emp_util

    # Filter out any base atom exceeding max_table_len
    if max_table_len is not None:
        for rk in list(cache.keys()):
            if cache[rk].length_mm > max_table_len + 0.005:
                overflow_bad.add(rk)

    # --- Step 2: Build Composite Super-Blocks & Run Beam DP Round 1 (~15 ms) ---
    dict_rks, recipes = _build_composite_dict_and_recipes(stats, base_rks, cache, cap_hi, len_cap)
    seed_plans = generate_candidate_plans(
        stats, max_plies=max_plies, max_sets=max_sets, max_table_len=max_table_len, n_candidates=6,
    )

    def _est_len_round1(rk: tuple[tuple[str, int], ...]) -> float:
        if rk in overflow_bad:
            return math.inf
        if rk in cache:
            return cache[rk].length_mm
        if rk in recipes and all(sub in cache for sub in recipes[rk]):
            parts = recipes[rk]
            raw_sum = sum(cache[sub].length_mm for sub in parts)
            # Calibrated seam-zipping saving (~1.8% per internal seam!)
            avg_sub = raw_sum / len(parts)
            return raw_sum - 0.018 * (len(parts) - 1) * avg_sub
        return stats.est_len_mm(_ratio_dict(rk), util_override=emp_util)

    dp_r1 = _beam_dp_plans(
        stats, dict_rks, _est_len_round1, rho_ub, cap_hi, len_cap, max_plies,
        only_dict_closure=False, max_depth=4, beam_width=64, extra_seed_plans=seed_plans,
    )
    _emit("dp_round1", f"Beam-DP vòng 1 tìm thấy {len(dp_r1)} phương án", {"n_dp": len(dp_r1)})

    # Pick Top 6 unique uncached markers from the Top 6 DP plans (prioritizing fabric share & stitchable composites!)
    uncached_weight: dict[tuple[tuple[str, int], ...], float] = defaultdict(float)
    for rank_i, (cost, _, ps) in enumerate(dp_r1[:6]):
        pw = 1.0 / (rank_i + 1.0)
        for r, p in ps.markers:
            rk = _ratio_key(r)
            if rk not in cache and rk not in overflow_bad:
                share = (p * _est_len_round1(rk)) / max(1.0, cost)
                uncached_weight[rk] += pw * (0.2 + share)
    to_nest_r2 = [rk for rk, _ in sorted(uncached_weight.items(), key=lambda x: -x[1])[:6]]

    # Also ensure every marker in Top-3 DP plans gets nested so we have >= 3 complete measured plans!
    for _, _, ps in dp_r1[:3]:
        for r, _ in ps.markers:
            rk = _ratio_key(r)
            if rk not in cache and rk not in overflow_bad and rk not in to_nest_r2:
                to_nest_r2.append(rk)

    # --- Step 3: Bottom-Up Seam-Zipping (`--stitch`) on DP-selected composites ---
    _nest_rks(to_nest_r2, max(coarse_sec * 1.3, 4.0), seed + 313, use_stitch=True, stage_label="seam_zip")

    # Handle `max_table_len` overflow feedback
    if max_table_len is not None:
        retry_rks = [
            rk for rk, res in cache.items()
            if max_table_len < res.length_mm <= max_table_len * 1.035
        ]
        if retry_rks:
            _nest_rks(retry_rks, max(coarse_sec * 2.5, 6.0), seed + 577, use_stitch=True, stage_label="repair_squeeze")
        for rk, res in cache.items():
            if res.length_mm > max_table_len + 0.005:
                overflow_bad.add(rk)

    # --- Step 4: Beam DP Round 2 on 100% REAL Measured Lengths (~10 ms) ---
    valid_cached_rks = [rk for rk in cache if rk not in overflow_bad]

    def _real_len(rk: tuple[tuple[str, int], ...]) -> float:
        if rk in overflow_bad or rk not in cache:
            return math.inf
        return cache[rk].length_mm

    rho_ub_real = min(0.97, max((cache[rk].util_pct / 100.0 for rk in valid_cached_rks), default=emp_util) + 0.01)
    dp_r2 = _beam_dp_plans(
        stats, valid_cached_rks, _real_len, rho_ub_real, cap_hi, len_cap, max_plies,
        only_dict_closure=True, max_depth=4, beam_width=64, extra_seed_plans=[ps for _, _, ps in dp_r1[:8]],
    )

    # Guarantee >= 3 distinct complete plans even under very tight max_table_len
    if len(dp_r2) < 3:
        tight_cap = max(1, cap_hi - 1) if max_table_len is not None else cap_hi
        extra_plans = generate_candidate_plans(
            stats,
            max_plies=max_plies,
            max_sets=min(max_sets or 99, tight_cap),
            max_table_len=(max_table_len * 0.90) if max_table_len is not None else None,
            n_candidates=5,
        )
        miss = []
        for ps in extra_plans:
            for r, _ in ps.markers:
                rk = _ratio_key(r)
                if rk not in cache and rk not in overflow_bad and rk not in miss:
                    miss.append(rk)
        if miss:
            _nest_rks(miss, coarse_sec, seed + 811, use_stitch=True, stage_label="ensure_3plans")
            if max_table_len is not None:
                for rk, res in cache.items():
                    if res.length_mm > max_table_len + 0.005:
                        overflow_bad.add(rk)
        valid_cached_rks = [rk for rk in cache if rk not in overflow_bad]
        dp_r2 = _beam_dp_plans(
            stats, valid_cached_rks, _real_len, rho_ub_real, cap_hi, len_cap, max_plies,
            only_dict_closure=True, max_depth=5, beam_width=64,
            extra_seed_plans=[ps for _, _, ps in dp_r1[:8]] + extra_plans,
        )

    # Select diverse top candidate plans (Best Util, Min Independent Spreads, Compact Table, plus top runners-up)
    selected_plans: list[PlanSpec] = []
    sel_sigs: set = set()

    def _add_sel(ps: PlanSpec) -> None:
        sig = ps.canonical_sig()
        if sig not in sel_sigs:
            sel_sigs.add(sig)
            selected_plans.append(ps)

    for _, _, ps in dp_r2[:2]:
        _add_sel(ps)
    if dp_r2:
        by_sp = sorted(dp_r2, key=lambda x: (x[1], len(x[2].markers), x[0]))
        _add_sel(by_sp[0][2])
        compact = [x for x in dp_r2 if max(sum(r.values()) for r, _ in x[2].markers) <= max(4, int(cap_hi * 0.65))]
        if compact:
            _add_sel(compact[0][2])
    for _, _, ps in dp_r2:
        if len(selected_plans) >= max(n_candidates, 4):
            break
        _add_sel(ps)

    # --- Step 4B: Weighted Polish OR Stagnation-Stop Anytime Polish ---
    if selected_plans and stale_limit_sec is not None and stale_limit_sec > 0:
        # Anytime polish loop: keeps polishing dominant markers until `stale_limit_sec` without > 1 cm gain!
        last_improv = time.perf_counter()
        best_fab = min(_plan_util_from_cache(stats, ps, cache)[1] for ps in selected_plans)
        rnd = 0
        while time.perf_counter() - last_improv < stale_limit_sec:
            rnd += 1
            # Re-rank selected_plans and pick dominant markers of Top-2 plans
            ranked_sel = sorted(selected_plans, key=lambda ps: _plan_util_from_cache(stats, ps, cache)[1])
            cand_w: dict[tuple[tuple[str, int], ...], float] = defaultdict(float)
            for ri, ps in enumerate(ranked_sel[:2]):
                tot_f = sum(cache[_ratio_key(r)].length_mm * p for r, p in ps.markers)
                for r, p in ps.markers:
                    rk = _ratio_key(r)
                    share = (cache[rk].length_mm * p) / max(1.0, tot_f)
                    if share >= 0.08:
                        cand_w[rk] = max(cand_w[rk], share * (1.0 if ri == 0 else 0.45))
            ordered_rks = [rk for rk, _ in sorted(cand_w.items(), key=lambda x: -x[1])]
            if not ordered_rks:
                break
            rem_stale = stale_limit_sec - (time.perf_counter() - last_improv)
            if rem_stale < 4.0:
                break
            rk = ordered_rks[(rnd - 1) % len(ordered_rks)]
            t_b = min(rem_stale, [10.0, 15.0, 22.0][min(2, (rnd - 1) // len(ordered_rks))])
            # Alternate between stitched warm-start (if recipe exists) and fresh Fast-LBF multi-seed
            use_st = (rk in recipes) and (rnd % 2 == 1)
            # Also polish a base atom directly on every 3rd round if rk is stitched, so future stitches start even tighter!
            if rk in recipes and rnd % 3 == 0:
                sub_rk = recipes[rk][0]
                _nest_rks([sub_rk], min(8.0, rem_stale), seed + 4000 + rnd * 41, use_stitch=False, stage_label="polish_atom")
            _nest_rks([rk], t_b, seed + 5000 + rnd * 73, use_stitch=use_st, stage_label="polish_anytime")
            # Re-run exact DP Round 2 on updated real lengths (takes 10 ms) in case another plan became optimal!
            dp_refresh = _beam_dp_plans(
                stats, valid_cached_rks, _real_len, rho_ub_real, cap_hi, len_cap, max_plies,
                only_dict_closure=True, max_depth=4, beam_width=64, extra_seed_plans=selected_plans,
            )
            if dp_refresh:
                _add_sel(dp_refresh[0][2])
            new_fab = min(_plan_util_from_cache(stats, ps, cache)[1] for ps in selected_plans)
            if new_fab < best_fab - 0.01:
                best_fab = new_fab
                last_improv = time.perf_counter()
    elif selected_plans and polish_budget_sec > 1.0:
        ranked_sel = sorted(selected_plans, key=lambda ps: _plan_util_from_cache(stats, ps, cache)[1])
        rk_weight: dict[tuple[tuple[str, int], ...], float] = defaultdict(float)
        for rank_i, ps in enumerate(ranked_sel[:2]):
            pw = 1.0 if rank_i == 0 else 0.35
            tot_f = sum(cache[_ratio_key(r)].length_mm * p for r, p in ps.markers)
            for r, p in ps.markers:
                rk = _ratio_key(r)
                share = (cache[rk].length_mm * p) / max(1.0, tot_f)
                if share >= 0.08:
                    rk_weight[rk] = max(rk_weight[rk], share * pw)
        if rk_weight:
            sum_w = sum(rk_weight.values())
            polish_jobs: list[MarkerJob] = []
            for idx, (rk, w) in enumerate(sorted(rk_weight.items(), key=lambda x: -x[1])):
                alloc = max(3.0, polish_budget_sec * (w / sum_w))
                rd = _ratio_dict(rk)
                s_blocks = [cache[sub].placements for sub in recipes[rk]] if (rk in recipes and all(sub in cache for sub in recipes[rk])) else None
                polish_jobs.append(MarkerJob(
                    job_key=json.dumps(rd, sort_keys=True),
                    ratio=rd,
                    mode=mode,
                    time_sec=alloc,
                    threads=0,
                    seed=seed + 2003 + idx * 31,
                    piece_angles=piece_angles,
                    stitch_blocks=s_blocks,
                    stale_sec=max(3.0, alloc * 0.5),
                ))
            _emit("polish", f"Tinh chỉnh {len(polish_jobs)} sơ đồ chủ lực", {"n_polish": len(polish_jobs)})
            for res in executor.run_batch(inp, polish_jobs):
                rk = _ratio_key(res.ratio)
                if res.length_mm < cache[rk].length_mm:
                    cache[rk] = res

    # --- Layer 3: Hard Validation Gate (`validator.py`) & Final Selection ---
    total_elapsed = time.perf_counter() - t0
    evaluated: list[dict[str, Any]] = []

    for ps in selected_plans:
        if any(_ratio_key(r) not in cache for r, _ in ps.markers):
            continue
        out_json = _assemble_output_json(ps, cache, max_plies)
        val = validate_cutting_plan(
            inp,
            out_json,
            mode=mode,
            max_plies=max_plies,
            max_sets=max_sets,
            max_table_len=max_table_len,
            piece_angles=piece_angles,
            check_order=True,
            elapsed_sec=total_elapsed,
        )
        if not val["valid"]:
            continue
        k = val["kpis"]
        proposed_limits = {
            "max_plies": max_plies if max_plies is not None else k["max_spread_plies"],
            "max_plies_source": "user" if max_plies is not None else "auto",
            "max_sets": max_sets if max_sets is not None else k["max_marker_sets"],
            "max_sets_source": "user" if max_sets is not None else "auto",
            "max_table_len_mm": round(max_table_len, 2) if max_table_len is not None else round(k["max_marker_len_m"] * 1000.0, 2),
            "max_table_len_source": "user" if max_table_len is not None else "auto",
        }
        evaluated.append({
            "name": ps.name,
            "strategy": ps.strategy,
            "proposed_limits": proposed_limits,
            "kpis": k,
            "markers_summary": val["markers_summary"],
            "validation": {
                "valid": val["valid"],
                "backend": val["backend"],
                "error_count": val["error_count"],
                "errors": val["errors"],
                "missing_pieces": val["missing_pieces"],
            },
            "output_json": out_json,
        })

    if evaluated:
        best_fab = min(e["kpis"]["total_fabric_m"] for e in evaluated)
        evaluated.sort(
            key=lambda e: (
                0 if abs(e["kpis"]["total_fabric_m"] - best_fab) <= 0.01 else 1,
                e["kpis"]["independent_spreads"] if abs(e["kpis"]["total_fabric_m"] - best_fab) <= 0.01 else 0,
                -e["kpis"]["overall_util_pct"],
                e["kpis"]["independent_spreads"],
                e["kpis"]["num_markers"],
            )
        )

    for i, e in enumerate(evaluated):
        e["rank"] = i + 1
        e["recommended"] = (i == 0)

    _emit("done", f"Hoàn tất {len(evaluated)} phương án hợp lệ", {"n_valid_plans": len(evaluated)})
    return {
        "valid": len(evaluated) > 0,
        "mode": mode,
        "elapsed_sec": round(total_elapsed, 3),
        "unique_markers_solved": len(cache),
        "best_plan": evaluated[0] if evaluated else None,
        "plans": evaluated,
    }


def main() -> None:
    p = argparse.ArgumentParser(description="IT Hackathon 2026 Finals — Two-Level Beam-DP Cut Order Planner")
    p.add_argument("input_json")
    p.add_argument("--mode", choices=("all_one_way", "set_one_way", "free_180"), default="free_180")
    p.add_argument("--max-plies", type=int, default=None)
    p.add_argument("--max-sets", type=int, default=None)
    p.add_argument("--max-table-len", type=float, default=None, help="Max cutting table length (mm)")
    p.add_argument("--piece-angles", type=str, default=None)
    p.add_argument("--coarse-sec", type=float, default=3.5)
    p.add_argument("--polish-sec", type=float, default=16.0)
    p.add_argument("--stale-sec", type=float, default=None, help="Stagnation stop patience (seconds without >1cm improvement)")
    p.add_argument("--concurrent", type=int, default=2)
    p.add_argument("--threads-per-job", type=int, default=2)
    p.add_argument("--workers", type=str, default="", help="Comma-separated remote worker URLs")
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--out", type=str, default=None, help="Write winning official JSON here")
    p.add_argument("--report", type=str, default=None, help="Write full multi-plan report JSON here")
    a = p.parse_args()

    inp = json.loads(open(a.input_json, encoding="utf-8").read())
    pa = json.loads(a.piece_angles) if a.piece_angles else None
    local_ex = LocalExecutor(max_concurrent=a.concurrent, threads_per_job=a.threads_per_job)
    if a.workers.strip():
        urls = [u.strip() for u in a.workers.split(",") if u.strip()]
        ex: MarkerExecutor = HttpClusterExecutor(urls, local_fallback=local_ex, include_local=True)
    else:
        ex = local_ex

    res = solve_cutting_plan(
        inp,
        mode=a.mode,
        max_plies=a.max_plies,
        max_sets=a.max_sets,
        max_table_len=a.max_table_len,
        piece_angles=pa,
        executor=ex,
        coarse_sec=a.coarse_sec,
        polish_budget_sec=a.polish_sec,
        stale_limit_sec=a.stale_sec,
        seed=a.seed,
    )
    if a.out and res["best_plan"]:
        open(a.out, "w", encoding="utf-8").write(json.dumps(res["best_plan"]["output_json"]))
    if a.report:
        open(a.report, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=2))

    summary = {
        "valid": res["valid"],
        "n_plans": len(res["plans"]),
        "unique_markers_solved": res["unique_markers_solved"],
        "elapsed_sec": res["elapsed_sec"],
        "plans": [
            {
                "rank": pl["rank"],
                "name": pl["name"],
                "util_pct": pl["kpis"]["overall_util_pct"],
                "total_fabric_m": pl["kpis"]["total_fabric_m"],
                "num_markers": pl["kpis"]["num_markers"],
                "independent_spreads": pl["kpis"]["independent_spreads"],
                "proposed_limits": pl["proposed_limits"],
            }
            for pl in res["plans"]
        ],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
