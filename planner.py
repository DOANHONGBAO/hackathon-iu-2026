#!/usr/bin/env python3
"""IT Hackathon 2026 Finals — Cut Order Planner (COP).

3-Layer architecture:
  1. Mathematical Order Decomposition: generates diverse exact plans (`sum p_k * r_k == order`)
     covering Max-Utilization (long mixed-size markers), Minimal-Markers / Zero-Tail
     (exact 2-marker & balanced splits), and Fast-Cutting / Minimal-Independent-Spreads.
     Auto-proposes optimal defaults for unspecified limits while strictly obeying any user/judge
     overrides (`max_plies`, `max_sets`, `max_table_len`).
  2. Two-Phase Decoupled Execution + Feedback Loop:
     - Deduplicates identical marker ratios across all candidate plans in a shared cache.
     - Coarse screening across all unique markers via pluggable `MarkerExecutor`
       (LocalExecutor or HttpClusterExecutor).
     - Automatic `max_table_len` repair feedback loop: retries tighter squeeze first, then
       re-decomposes overflowing markers cleanly so 100% of markers fit the cutting table.
     - Fabric-weighted Polish phase: allocates deeper time budget to the highest-ply markers
       of the top candidate plans.
  3. Hard Validation Gate (`validator.py`) & Selection:
     - Validates every candidate plan (0 overlap, exact order, exact mode, exact limits).
     - Guarantees >= 3 distinct feasible plans (Section 1.2) and picks the highest overall
       utilization plan (breaking <= 1 cm fabric ties by fewest independent spreads).
"""
from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import dataclass, field
import json
import math
import time
from typing import Any

from executor import HttpClusterExecutor, LocalExecutor, MarkerExecutor, MarkerJob, MarkerResult
from validator import _poly_area, validate_cutting_plan


def _ratio_key(ratio: dict[str, int]) -> tuple[tuple[str, int], ...]:
    return tuple(sorted((k, int(v)) for k, v in ratio.items() if int(v) > 0))


def _ratio_dict(rk: tuple[tuple[str, int], ...]) -> dict[str, int]:
    return {k: v for k, v in rk}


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
    """Split `total_plies` into spreads each <= `max_plies` (minimum number of spreads)."""
    if total_plies <= 0:
        return []
    if max_plies is None or total_plies <= max_plies:
        return [total_plies]
    n_sp = math.ceil(total_plies / max_plies)
    # Use full `max_plies` spreads + remainder (or balanced; same spread count & fabric!)
    full = total_plies // max_plies
    rem = total_plies % max_plies
    out = [max_plies] * full
    if rem > 0:
        out.append(rem)
    assert len(out) == n_sp and sum(out) == total_plies and all(1 <= x <= max_plies for x in out)
    return out


@dataclass
class PlanSpec:
    name: str
    strategy: str
    # list of (ratio_dict, total_plies)
    markers: list[tuple[dict[str, int], int]]
    max_plies_cap: int | None = None

    def canonical_sig(self) -> tuple[tuple[tuple[tuple[str, int], ...], int], ...]:
        agg: dict[tuple[tuple[str, int], ...], int] = defaultdict(int)
        for r, p in self.markers:
            agg[_ratio_key(r)] += int(p)
        return tuple(sorted((rk, p) for rk, p in agg.items() if p > 0))

    def normalized(self) -> "PlanSpec":
        """Merge identical ratios and sort by total plies * total sets descending."""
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
        # Conservative length estimate (at 83.5% util) for initial table-length planning
        self.est_util = 0.835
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
        # Small markers have slightly lower efficiency (more edge overhead)
        n_sets = sum(ratio.values())
        edge_factor = 1.0 + (0.045 / max(1.0, float(n_sets)))
        return max(min_x, (area / (self.W * u)) * edge_factor)

    def marker_pieces(self, ratio: dict[str, int]) -> int:
        return sum(self.pcs_by_size[s] * c for s, c in ratio.items() if c > 0)

    def fits_limits(
        self,
        ratio: dict[str, int],
        cap_sets: int,
        len_cap_mm: float | None,
        max_pieces_soft: int = 360,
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
    """Guaranteed-exact greedy decomposition of `rem` within `(cap_sets, len_cap_mm)`."""
    rem = {s: int(q) for s, q in rem.items() if int(q) > 0}
    out: list[tuple[dict[str, int], int]] = []
    while rem:
        sizes = sorted(rem.keys(), key=lambda s: -rem[s])
        total_rem = sum(rem.values())
        g = _gcd_list(list(rem.values()))

        # Check if remaining order fits in a SINGLE marker!
        best_single = None
        for d in _divisors(g):
            p = g // d
            r = {s: rem[s] // p for s in sizes}
            if stats.fits_limits(r, cap_sets, len_cap_mm):
                # Prefer largest sets (smallest p) that fits cleanly
                if best_single is None or sum(r.values()) > sum(best_single[0].values()):
                    best_single = (r, p)
        if best_single is not None:
            out.append(best_single)
            break

        # Choose target ratio proportional to `rem`
        target_sets = min(cap_sets, total_rem)
        if len_cap_mm is not None:
            avg_l = sum(stats.len_by_size_mm[s] * rem[s] for s in sizes) / total_rem
            target_sets = min(target_sets, max(1, int(len_cap_mm / max(1.0, avg_l))))
        max_pcs_sets = max(1, int(300 // max(1.0, stats.avg_pcs_per_set)))
        target_sets = min(target_sets, max_pcs_sets)

        # Build proportional integer ratio
        raw = {s: rem[s] * target_sets / total_rem for s in sizes}
        r = {s: int(math.floor(raw[s])) for s in sizes}
        # Ensure at least 1 of largest size if all 0
        if sum(r.values()) == 0:
            r[sizes[0]] = 1
        # Fill remaining set slots by largest fractional remainder
        fracs = sorted(sizes, key=lambda s: -(raw[s] - r[s]))
        for s in fracs:
            if sum(r.values()) >= target_sets:
                break
            cand = dict(r)
            cand[s] += 1
            if cand[s] <= rem[s] and stats.fits_limits(cand, cap_sets, len_cap_mm):
                r = cand

        # Shrink if over len_cap_mm
        while sum(r.values()) > 1 and not stats.fits_limits(r, cap_sets, len_cap_mm):
            drop_s = max((s for s, c in r.items() if c > 0), key=lambda s: (r[s] / max(1, rem[s]), stats.len_by_size_mm[s]))
            r[drop_s] -= 1
        r = {s: c for s, c in r.items() if c > 0}
        if not r:
            # Extreme tight table len: 1 set of smallest-length remaining size
            s0 = min(sizes, key=lambda s: stats.len_by_size_mm[s])
            r = {s0: 1}

        p_max = min(rem[s] // r[s] for s in r)
        p = p_max
        if ply_align and ply_align > 1 and p >= ply_align:
            p = (p // ply_align) * ply_align
        elif prefer_max_plies and p > prefer_max_plies:
            # Align to a multiple of prefer_max_plies if close, else keep full p_max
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
    """Systematically search for ultra-clean 1-marker and 2-marker (or 3-marker zero-tail)
    decompositions `p1 * r1 + p2 * r2 == order` within `(cap_sets, len_cap_mm)`."""
    order = stats.order
    sizes = stats.sizes
    found: list[PlanSpec] = []
    seen: set = set()

    # Single-size exact factorizations + balanced 2-marker splits (critical for dev3-105-pcs!)
    if len(sizes) == 1:
        sz = sizes[0]
        N = order[sz]
        # Pure 1-marker factorizations: k sets x (N/k) plies
        for k in sorted(_divisors(N), reverse=True):
            r = {sz: k}
            if stats.fits_limits(r, cap_sets, len_cap_mm):
                p = N // k
                ps = PlanSpec(f"1-Sơ đồ ({k} bộ × {p} lớp)", "single_exact", [(r, p)]).normalized()
                if ps.canonical_sig() not in seen:
                    seen.add(ps.canonical_sig())
                    found.append(ps)
        # Balanced 2-marker splits (k1 sets x p1 + k2 sets x p2 = N) for non-divisors or >=3 plans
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

    # Multi-size exact 2-marker search: enumerate candidate primary ply counts p1
    g_all = _gcd_list(list(order.values()))
    max_o = max(order.values())
    cand_p1: set[int] = set()
    # Multiples of g_all (covers 100% of GCD-aligned solutions like 60, 55, 115, 80...)
    step = g_all if g_all >= 5 else 1
    for p1 in range(step, max_o + 1, step):
        cand_p1.add(p1)
    # Also exact floor breakpoints o_s // k for k in 1..cap_sets (handles prime/non-GCD orders!)
    for o in order.values():
        for k in range(1, min(cap_sets, o) + 1):
            q = o // k
            if q >= 1:
                cand_p1.add(q)
                if q > 1:
                    cand_p1.add(q - 1)

    for p1 in sorted(cand_p1, reverse=True):
        # Maximum sets of each size achievable at p1 plies
        r1_max = {s: order[s] // p1 for s in sizes}
        if sum(r1_max.values()) == 0:
            continue

        # Build candidate r1 vectors: full r1_max (scaled down if > cap_sets/len_cap) + slight trims
        r1_cands: list[dict[str, int]] = []
        if stats.fits_limits(r1_max, cap_sets, len_cap_mm):
            r1_cands.append({s: c for s, c in r1_max.items() if c > 0})
            # Also try trimming 1 set from 1 size so remainder has a cleaner GCD!
            for s_trim in sizes:
                if r1_max[s_trim] > 0 and sum(r1_max.values()) > 2:
                    r_alt = dict(r1_max)
                    r_alt[s_trim] -= 1
                    r_alt = {s: c for s, c in r_alt.items() if c > 0}
                    if r_alt:
                        r1_cands.append(r_alt)
        else:
            # Scale proportionally to fit cap_sets & len_cap_mm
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
    """Analytical score predicting overall fabric utilization + operational compactness.
    Higher score is better!"""
    tot_area = 0.0
    tot_est_fabric = 0.0
    spreads = 0
    for r, p in plan.markers:
        n_sets = sum(r.values())
        n_sz = len([c for c in r.values() if c > 0])
        # Empirical utilization model for 0/180 strip packing:
        # Base 88.2%, edge penalty scales ~ 1/n_sets, size-mixing bonus for >=2 sizes
        size_mix_bonus = 0.008 * min(n_sz - 1, 3) / 3.0 if len(stats.sizes) > 1 else 0.0
        # Slight penalty when marker has too many pieces (>220) to converge fast in short time
        pcs = stats.marker_pieces(r)
        complexity_pen = max(0.0, (pcs - 220) / 1000.0) * 0.015
        pred_util = min(0.92, 0.885 + size_mix_bonus - (0.048 / (n_sets + 0.35)) - complexity_pen)
        m_area = sum(stats.area_by_size[s] * c for s, c in r.items())
        tot_area += m_area * p
        tot_est_fabric += (m_area / pred_util) * p
        spreads += len(_split_plies(p, max_plies))
    pred_overall = (tot_area / tot_est_fabric) * 100.0 if tot_est_fabric > 0 else 0.0
    # Slight tie-break preference for fewer markers & fewer independent spreads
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
    """Layer 1: Generate a diverse set of mathematically exact candidate Cutting Plans."""
    # Determine effective upper bound on sets per marker
    auto_max_sets = min(24, max(10, int(310 // max(1.0, stats.avg_pcs_per_set))))
    if max_table_len is not None:
        min_sz_len = min(stats.len_by_size_mm.values())
        auto_max_sets = min(auto_max_sets, max(1, int(max_table_len / max(1.0, min_sz_len)) + 1))
    cap_hi = min(max_sets, auto_max_sets) if max_sets is not None else auto_max_sets
    cap_hi = max(1, cap_hi)

    # Slightly conservative planning length cap (98.5% of max_table_len) to reduce overflow retries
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

    # 1. Exact 1-marker & 2-marker searches at multiple cap levels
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

    # 2. Proportional greedy multi-marker plans across caps & ply alignments
    g_all = _gcd_list(list(stats.order.values()))
    for cap in caps_to_try:
        mk = _greedy_finish(stats, stats.order, cap, len_cap, prefer_max_plies=max_plies)
        _add(PlanSpec(f"Đa sơ đồ chuẩn (tối đa {cap} bộ)", "proportional", mk))
        if max_plies is not None:
            mk_sp = _greedy_finish(stats, stats.order, cap, len_cap, ply_align=max_plies)
            _add(PlanSpec(f"Ít bàn trải (căn {max_plies} lớp)", "min_spreads", mk_sp))
        elif g_all >= 5:
            # Also try GCD-aligned greedy for clean ply multiples
            mk_g = _greedy_finish(stats, stats.order, cap, len_cap, ply_align=g_all * 2)
            _add(PlanSpec(f"Chia lớp gọn (bội {g_all * 2})", "ply_aligned", mk_g))

    # 3. Ensure at least 3 distinct plans even under extreme limits (e.g. max_sets=1 or 2)
    if len(pool) < 3:
        # Per-size pure markers (1 size per marker)
        per_sz = []
        for s in stats.sizes:
            q = stats.order[s]
            k = min(cap_hi, q)
            if len_cap is not None:
                k = min(k, max(1, int(len_cap / max(1.0, stats.len_by_size_mm[s]))))
            while k > 1 and not stats.fits_limits({s: k}, cap_hi, len_cap):
                k -= 1
            p_full = q // k
            if p_full > 0:
                per_sz.append(({s: k}, p_full))
            if q % k > 0:
                per_sz.append(({s: q % k}, 1))
        _add(PlanSpec("Tách từng cỡ độc lập", "per_size", per_sz))

        # 1-set-per-size fallback
        one_each = [({s: 1}, q) for s, q in stats.order.items()]
        _add(PlanSpec("Đơn cỡ cơ bản (1 bộ/sơ đồ)", "unit_sets", one_each))

    # Rank pool and select a DIVERSE portfolio of up to `n_candidates` plans:
    # - Top 2 highest predicted utilization
    # - Best minimal-marker / 2-marker plan
    # - Best minimal-independent-spreads plan
    # - Best compact (shorter table length / <=8 sets) plan
    # - Fill remaining slots by predicted utilization
    all_plans = list(pool.values())
    scored = sorted(all_plans, key=lambda ps: _heuristic_plan_score(stats, ps, max_plies), reverse=True)

    selected: list[PlanSpec] = []
    sel_sigs: set = set()

    def _pick(ps: PlanSpec | None, label: str | None = None) -> None:
        if ps is None:
            return
        sig = ps.canonical_sig()
        if sig not in sel_sigs:
            if label:
                ps = PlanSpec(label, ps.strategy, ps.markers, ps.max_plies_cap)
            selected.append(ps)
            sel_sigs.add(sig)

    # Top 2 by predicted utilization
    for ps in scored[:2]:
        _pick(ps)

    # Best minimal-spreads plan (fastest cutting!)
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

    # Best compact-table plan (max sets <= max(4, cap_hi * 2 // 3))
    compact_cap = max(2, min(8, int(cap_hi * 0.7)))
    compact_cands = [ps for ps in scored if max(sum(r.values()) for r, _ in ps.markers) <= compact_cap]
    if compact_cands:
        _pick(compact_cands[0])

    # Best minimal-markers plan
    by_markers = sorted(
        all_plans,
        key=lambda ps: (len(ps.markers), -_heuristic_plan_score(stats, ps, max_plies)[0]),
    )
    if by_markers:
        _pick(by_markers[0])

    # Fill up to n_candidates with next highest predicted utilization
    for ps in scored:
        if len(selected) >= n_candidates:
            break
        _pick(ps)

    return selected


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
    """Returns (overall_util_pct, total_fabric_m, max_len_mm)."""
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
    coarse_sec: float = 3.0,
    polish_budget_sec: float = 18.0,
    n_candidates: int = 5,
    seed: int = 1,
    progress_cb: Any = None,
) -> dict[str, Any]:
    """Full 3-Layer Cut Order Planner returning >= 3 validated feasible plans,
    automatically selecting the highest fabric-utilization plan."""
    t0 = time.perf_counter()
    if executor is None:
        executor = LocalExecutor(max_concurrent=2, threads_per_job=2)
    stats = DatasetStats(inp)

    def _emit(stage: str, msg: str, extra: dict[str, Any] | None = None) -> None:
        if progress_cb:
            progress_cb({"stage": stage, "message": msg, "elapsed_sec": round(time.perf_counter() - t0, 2), **(extra or {})})

    # --- Layer 1: Mathematical candidate generation ---
    plans = generate_candidate_plans(
        stats,
        max_plies=max_plies,
        max_sets=max_sets,
        max_table_len=max_table_len,
        n_candidates=max(n_candidates, 5),
    )
    _emit("decompose", f"Sinh {len(plans)} phương án ứng viên", {"n_plans": len(plans)})

    # Global ratio -> best MarkerResult cache
    cache: dict[tuple[tuple[str, int], ...], MarkerResult] = {}

    def _run_missing(target_plans: list[PlanSpec], base_sec: float, run_seed: int) -> None:
        missing_rks: list[tuple[tuple[str, int], ...]] = []
        seen_rks: set = set()
        for ps in target_plans:
            for r, _ in ps.markers:
                rk = _ratio_key(r)
                if rk not in cache and rk not in seen_rks:
                    seen_rks.add(rk)
                    missing_rks.append(rk)
        if not missing_rks:
            return
        jobs = []
        for idx, rk in enumerate(missing_rks):
            rd = _ratio_dict(rk)
            pcs = stats.marker_pieces(rd)
            # Scale coarse time modestly with piece count (tiny 20-piece markers need less than 200-piece markers)
            t_j = max(1.5, base_sec * min(1.5, max(0.6, pcs / 110.0)))
            jobs.append(MarkerJob(
                job_key=json.dumps(rd, sort_keys=True),
                ratio=rd,
                mode=mode,
                time_sec=t_j,
                threads=0,
                seed=run_seed + idx * 17,
                piece_angles=piece_angles,
            ))
        _emit("coarse", f"Giác sơ bộ {len(jobs)} sơ đồ duy nhất", {"n_markers": len(jobs)})
        for res in executor.run_batch(inp, jobs):
            rk = _ratio_key(res.ratio)
            if rk not in cache or res.length_mm < cache[rk].length_mm:
                cache[rk] = res

    # --- Layer 2A: Coarse screening ---
    _run_missing(plans, coarse_sec, seed)

    # --- Layer 2B: max_table_len feedback & automatic repair ---
    if max_table_len is not None:
        # Step 1: If any marker slightly exceeds max_table_len (< 3.5%), retry with stronger squeeze
        retry_jobs = []
        for rk, res in list(cache.items()):
            if max_table_len < res.length_mm <= max_table_len * 1.035:
                retry_jobs.append(MarkerJob(
                    job_key=res.job_key,
                    ratio=res.ratio,
                    mode=mode,
                    time_sec=max(coarse_sec * 2.5, 6.0),
                    threads=0,
                    seed=seed + 503,
                    piece_angles=piece_angles,
                ))
        if retry_jobs:
            _emit("repair_squeeze", f"Ép chặt {len(retry_jobs)} sơ đồ vượt nhẹ chiều dài bàn cắt")
            for res in executor.run_batch(inp, retry_jobs):
                rk = _ratio_key(res.ratio)
                if res.length_mm < cache[rk].length_mm:
                    cache[rk] = res

        # Step 2: Repair any plan still containing an overflowing marker by reducing cap_sets & re-decomposing
        repaired_plans: list[PlanSpec] = []
        repaired_sigs: set = set()
        for ps in plans:
            overflows = [r for r, _ in ps.markers if cache[_ratio_key(r)].length_mm > max_table_len + 0.005]
            if not overflows:
                if ps.canonical_sig() not in repaired_sigs:
                    repaired_sigs.add(ps.canonical_sig())
                    repaired_plans.append(ps)
                continue
            # Keep valid markers from this plan, re-decompose the combined order of overflowing markers
            kept: list[tuple[dict[str, int], int]] = []
            rem_order: dict[str, int] = defaultdict(int)
            worst_sets = 10**9
            worst_ratio_obs = 0.80
            for r, p in ps.markers:
                res = cache[_ratio_key(r)]
                if res.length_mm <= max_table_len + 0.005:
                    kept.append((r, p))
                else:
                    worst_sets = min(worst_sets, sum(r.values()))
                    worst_ratio_obs = min(worst_ratio_obs, res.util_pct / 100.0)
                    for s, c in r.items():
                        rem_order[s] += c * p
            new_cap = max(1, worst_sets - 1)
            if max_sets is not None:
                new_cap = min(new_cap, max_sets)
            # Tighten length cap using observed actual utilization
            tight_len = max_table_len * min(0.95, worst_ratio_obs / stats.est_util)
            repl = _greedy_finish(stats, dict(rem_order), new_cap, tight_len, prefer_max_plies=max_plies)
            cand = PlanSpec(ps.name + " (điều chỉnh bàn cắt)", ps.strategy, kept + repl).normalized()
            if _verify_decomp(stats.order, cand.markers) and cand.canonical_sig() not in repaired_sigs:
                repaired_sigs.add(cand.canonical_sig())
                repaired_plans.append(cand)
        plans = repaired_plans
        _run_missing(plans, coarse_sec, seed + 701)

        # Ensure >= 3 feasible plans if tight table length pruned too many
        feasible_now = [
            ps for ps in plans
            if all(cache[_ratio_key(r)].length_mm <= max_table_len + 0.005 for r, _ in ps.markers)
        ]
        if len(feasible_now) < 3:
            # Generate extra smaller-cap plans explicitly under tightened length cap
            extra = generate_candidate_plans(
                stats,
                max_plies=max_plies,
                max_sets=min(max_sets or 99, max(1, min((max(sum(r.values()) for r, _ in ps.markers) for ps in plans), default=4) - 1)),
                max_table_len=max_table_len * 0.90,
                n_candidates=5,
            )
            for ps in extra:
                if ps.canonical_sig() not in {x.canonical_sig() for x in plans}:
                    plans.append(ps)
            _run_missing(plans, coarse_sec, seed + 907)

    # Filter plans whose markers fit max_table_len (if specified)
    def _fits_table(ps: PlanSpec) -> bool:
        if max_table_len is None:
            return True
        return all(cache[_ratio_key(r)].length_mm <= max_table_len + 0.009 for r, _ in ps.markers)

    feasible_plans = [ps for ps in plans if _fits_table(ps)]
    if not feasible_plans:
        feasible_plans = plans

    # Rank plans by measured coarse utilization
    feasible_plans.sort(key=lambda ps: _plan_util_from_cache(stats, ps, cache)[0], reverse=True)

    # --- Layer 2C: Fabric-weighted Polish on Top-2 plans' dominant markers ---
    if polish_budget_sec > 1.0 and feasible_plans:
        # Compute total fabric weight of each unique ratio across Top-2 plans
        top_plans = feasible_plans[:2]
        rk_weight: dict[tuple[tuple[str, int], ...], float] = defaultdict(float)
        for rank_i, ps in enumerate(top_plans):
            plan_w = 1.0 if rank_i == 0 else 0.35
            tot_f = sum(cache[_ratio_key(r)].length_mm * p for r, p in ps.markers)
            for r, p in ps.markers:
                rk = _ratio_key(r)
                share = (cache[rk].length_mm * p) / max(1.0, tot_f)
                if share >= 0.08:  # only polish markers contributing >= 8% of fabric
                    rk_weight[rk] = max(rk_weight[rk], share * plan_w)
        if rk_weight:
            sum_w = sum(rk_weight.values())
            polish_jobs: list[MarkerJob] = []
            for idx, (rk, w) in enumerate(sorted(rk_weight.items(), key=lambda x: -x[1])):
                alloc = max(3.0, polish_budget_sec * (w / sum_w))
                rd = _ratio_dict(rk)
                polish_jobs.append(MarkerJob(
                    job_key=json.dumps(rd, sort_keys=True),
                    ratio=rd,
                    mode=mode,
                    time_sec=alloc,
                    threads=0,
                    seed=seed + 2003 + idx * 31,
                    piece_angles=piece_angles,
                ))
            _emit("polish", f"Tinh chỉnh {len(polish_jobs)} sơ đồ chủ lực", {"n_polish": len(polish_jobs)})
            for res in executor.run_batch(inp, polish_jobs):
                rk = _ratio_key(res.ratio)
                if res.length_mm < cache[rk].length_mm:
                    cache[rk] = res

    # --- Layer 3: Hard Validation Gate (validator.py) & Final Selection ---
    total_elapsed = time.perf_counter() - t0
    evaluated: list[dict[str, Any]] = []

    for ps in feasible_plans:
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
        # Proposed optimal limits (Section 3.1: display user override if given, else software-proposed optimal!)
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

    # Rank valid plans: highest overall_util_pct; tie within 1 cm (0.01 m) total fabric -> fewest independent_spreads!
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

    # Human-friendly Vietnamese labels on top 3+ plans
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
    p = argparse.ArgumentParser(description="IT Hackathon 2026 Finals — Cut Order Planner")
    p.add_argument("input_json")
    p.add_argument("--mode", choices=("all_one_way", "set_one_way", "free_180"), default="free_180")
    p.add_argument("--max-plies", type=int, default=None)
    p.add_argument("--max-sets", type=int, default=None)
    p.add_argument("--max-table-len", type=float, default=None, help="Max cutting table length (mm)")
    p.add_argument("--piece-angles", type=str, default=None)
    p.add_argument("--coarse-sec", type=float, default=3.0)
    p.add_argument("--polish-sec", type=float, default=16.0)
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
        seed=a.seed,
    )
    if a.out and res["best_plan"]:
        open(a.out, "w", encoding="utf-8").write(json.dumps(res["best_plan"]["output_json"]))
    if a.report:
        open(a.report, "w", encoding="utf-8").write(json.dumps(res, ensure_ascii=False, indent=2))

    # Print concise summary to stdout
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
