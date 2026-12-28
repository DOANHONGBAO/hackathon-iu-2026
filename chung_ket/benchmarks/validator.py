"""Independent Strict Validator & Official Metrics Engine (EPS = 0.01 mm).

IMPORTANT DESIGN GUARANTEE:
This module intentionally imports ZERO code from `backend/` or `solver/` so
validation is 100% unbiased and completely independent of solver internals.

Checks enforced (strict tolerance EPS = 0.01 mm):
1. Schema integrity & finite coordinates on both input and output JSON.
2. Fabric & cutting table bounds:
   - `x >= -EPS`, `-EPS <= y <= W + EPS`
   - `x <= max_table_length + EPS` and `L_m <= max_table_length + EPS` when user sets `max_table_length`.
3. Pairwise no-overlap (touching allowed, gap = 0):
   - Uses `shapely.STRtree` + dual inward erosion (`buffer(-EPS/2)`) to strictly detect
     any geometric overlap exceeding `0.01 mm` penetration depth (with direct area fallback
     for ultra-thin slivers).
4. Exact rigid geometry preservation & no reflection (NO flip):
   - Exact vertex count and vertex ordering match input template `P`.
   - Must satisfy `Q[i] = T + Rot(theta) * P[i]` with `theta in {0, 180}` and
     per-vertex Euclidean error `<= EPS` across all vertices.
   - Explicit signed-area orientation parity check + mirror-flip diagnostic.
5. Orientation mode enforcement (`all_one_way`, `per_set_one_way`, `free_180`).
6. Hard constraint enforcement for any user-provided limit:
   - `spread <= max_plies`
   - unique `set_id` count on marker `<= max_sets_per_marker`
   - marker length `L_m <= max_table_length + EPS`
7. Set completeness (every `(marker_id, set_id)` contains exact piece counts for its `size`)
   and exact order match (`produced[size] == order[size]`, zero surplus / zero deficit).
8. Independent calculation of all 8 official metrics + per-size fabric norm +
   Competition Score building blocks.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

import numpy as np
from shapely.geometry import Polygon
from shapely.strtree import STRtree

EPS: float = 0.01  # mm (strict Final Round specification tolerance)
VALID_ORIENTATION_MODES: tuple[str, ...] = (
    "all_one_way",
    "per_set_one_way",
    "free_180",
)

_CANONICAL_SIZE_ORDER = {"XXS": 0, "XS": 1, "S": 2, "M": 3, "L": 4, "XL": 5, "XXL": 6, "3XL": 7}


def sort_sizes(sizes: list[str]) -> list[str]:
    return sorted(sizes, key=lambda s: (_CANONICAL_SIZE_ORDER.get(str(s).upper(), 99), str(s)))


def _is_finite_num(v: Any) -> bool:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return False
    return math.isfinite(float(v))


def _signed_area(pts: np.ndarray) -> float:
    """Shoelace signed area of Nx2 polygon vertices."""
    if len(pts) < 3:
        return 0.0
    x = pts[:, 0]
    y = pts[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def _minimax_translation_error(diff: np.ndarray) -> float:
    """Smallest achievable max Euclidean vertex residual over all translations T in R^2.

    For `diff[i] = Q[i] - R*P[i]`, the optimal center is well approximated by the
    axis-aligned bounding-box midpoint (and checked against the mean, taking min).
    """
    mid = 0.5 * (np.min(diff, axis=0) + np.max(diff, axis=0))
    mean = np.mean(diff, axis=0)
    err_mid = float(np.max(np.linalg.norm(diff - mid, axis=1)))
    err_mean = float(np.max(np.linalg.norm(diff - mean, axis=1)))
    return min(err_mid, err_mean)


def check_rigid_0_or_180(
    orig_pts: np.ndarray,
    placed_pts: np.ndarray,
    eps: float = EPS,
) -> tuple[set[int], float, str | None]:
    """Check whether `placed_pts` matches `T + Rot(theta) * orig_pts` for theta in {0, 180}.

    Returns:
      - `allowed_angles`: subset of `{0, 180}` matching within `eps` (exact vertex order, NO flip).
      - `best_err_mm`: smallest max-vertex error among {0°, 180°}.
      - `diagnostic`: human-readable hint if invalid (e.g., detected mirror flip or wrong vertex count).
    """
    if placed_pts.shape != orig_pts.shape:
        return set(), float("inf"), f"số đỉnh không khớp ({len(placed_pts)} != {len(orig_pts)})"

    if len(orig_pts) < 3:
        return set(), float("inf"), "đa giác có ít hơn 3 đỉnh"

    # Guard 1: Check 0° (Q - P == const) and 180° (Q + P == const) in exact vertex order
    err_0 = _minimax_translation_error(placed_pts - orig_pts)
    err_180 = _minimax_translation_error(placed_pts + orig_pts)

    # Guard 2: Explicit signed-area parity anti-flip guard (rigid 0°/180° has det(R) = +1)
    sa_orig = _signed_area(orig_pts)
    sa_placed = _signed_area(placed_pts)
    flipped_orientation = (
        abs(sa_orig) > 1e-3 and abs(sa_placed) > 1e-3 and (sa_orig * sa_placed < 0.0)
    )

    angles: set[int] = set()
    if not flipped_orientation:
        if err_0 <= eps:
            angles.add(0)
        if err_180 <= eps:
            angles.add(180)

    best_err = min(err_0, err_180)
    if angles:
        return angles, best_err, None

    # Build sharp diagnostic for FAIL report
    if flipped_orientation:
        return set(), best_err, "phát hiện lật gương (đổi chiều định hướng đa giác)"

    # Check if placed matches horizontal or vertical reflection (even with reversed winding)
    flip_x_pts = np.column_stack((-orig_pts[:, 0], orig_pts[:, 1]))
    flip_y_pts = np.column_stack((orig_pts[:, 0], -orig_pts[:, 1]))
    err_fx = min(
        _minimax_translation_error(placed_pts - flip_x_pts),
        _minimax_translation_error(placed_pts - flip_x_pts[::-1]),
    )
    err_fy = min(
        _minimax_translation_error(placed_pts - flip_y_pts),
        _minimax_translation_error(placed_pts - flip_y_pts[::-1]),
    )
    if min(err_fx, err_fy) <= eps * 2.0:
        return set(), best_err, "phát hiện phép phản xạ / lật gương (cấm lật)"

    # Check reversed vertex order
    err_rev_0 = _minimax_translation_error(placed_pts - orig_pts[::-1])
    err_rev_180 = _minimax_translation_error(placed_pts + orig_pts[::-1])
    if min(err_rev_0, err_rev_180) <= eps:
        return set(), best_err, "thứ tự đỉnh bị đảo ngược"

    return (
        set(),
        best_err,
        f"không khớp phép biến đổi cứng 0°/180° (sai số đỉnh lớn nhất={best_err:.4f} mm > {eps} mm)",
    )


def _check_pair_overlap(
    poly_a: Polygon,
    poly_b: Polygon,
    shrunk_a: Polygon,
    shrunk_b: Polygon,
    eps: float = EPS,
) -> tuple[bool, float]:
    """Return `(is_violation, raw_overlap_area_mm2)` using strict `eps = 0.01 mm` depth threshold.

    Two polygons may touch along edges/vertices (`gap = 0`) and may even have
    floating-point seam overlap `<= eps`. Dual inward erosion by `eps / 2`
    separates any pair whose penetration depth is `<= eps`, while preserving
    a positive-area core whenever penetration depth strictly exceeds `eps`.
    """
    if not poly_a.intersects(poly_b):
        return False, 0.0

    raw_inter = poly_a.intersection(poly_b)
    raw_area = float(raw_inter.area)
    if raw_area <= 1e-7:
        # Pure point/edge touching (zero area)
        return False, 0.0

    # Primary strict penetration-depth test: shrink both polygons inward by eps / 2
    if not shrunk_a.is_empty and not shrunk_b.is_empty:
        core_inter = shrunk_a.intersection(shrunk_b)
        if float(core_inter.area) > 1e-7:
            return True, raw_area
        return False, raw_area

    # Fallback for ultra-thin degenerate slivers whose width < eps
    # Require intersection polygon itself to have non-negligible area (> (eps)^2 = 1e-4 mm^2)
    return (raw_area > eps * eps), raw_area


@dataclass
class ValidationReport:
    valid: bool
    status: str  # "PASS" | "FAIL"
    errors: list[str] = field(default_factory=list)
    metrics: dict[str, Any] = field(default_factory=dict)
    marker_details: list[dict[str, Any]] = field(default_factory=list)
    order_check: dict[str, dict[str, int]] = field(default_factory=dict)
    max_vertex_error_mm: float = 0.0
    overlap_violations: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "status": self.status,
            "error_count": len(self.errors),
            "errors": list(self.errors),
            "metrics": dict(self.metrics),
            "marker_details": list(self.marker_details),
            "order_check": dict(self.order_check),
            "max_vertex_error_mm": round(self.max_vertex_error_mm, 6),
            "overlap_violations": list(self.overlap_violations),
        }


def validate_solution(
    inp: dict[str, Any],
    out: dict[str, Any],
    *,
    orientation_mode: str = "free_180",
    max_plies: int | None = None,
    max_sets_per_marker: int | None = None,
    max_table_length: float | None = None,
    runtime_seconds: float = 0.0,
    eps: float = EPS,
) -> ValidationReport:
    """Independently validate a Cutting Plan output JSON against all Final Round rules.

    Also computes all 8 mandatory metrics + per-size fabric norm + total piece/fabric
    areas required for Competition Score aggregation.
    """
    errors: list[str] = []
    overlap_violations: list[dict[str, Any]] = []

    # ------------------------------------------------------------------
    # 0. Input & Mode Sanity
    # ------------------------------------------------------------------
    if orientation_mode not in VALID_ORIENTATION_MODES:
        errors.append(
            f"orientation_mode='{orientation_mode}' không hợp lệ (chỉ nhận {VALID_ORIENTATION_MODES})."
        )
        return ValidationReport(valid=False, status="FAIL", errors=errors)

    if not isinstance(inp, dict) or not _is_finite_num(inp.get("W")) or float(inp["W"]) <= 0:
        errors.append("Input JSON thiếu hoặc sai trường W > 0.")
        return ValidationReport(valid=False, status="FAIL", errors=errors)

    W = float(inp["W"])
    order_raw = inp.get("order")
    pieces_raw = inp.get("pieces")
    if not isinstance(order_raw, dict) or not isinstance(pieces_raw, list) or len(pieces_raw) == 0:
        errors.append("Input JSON thiếu `order` hoặc `pieces`.")
        return ValidationReport(valid=False, status="FAIL", errors=errors)

    # Parse input templates by (size, piece_id)
    templates: dict[tuple[str, str], np.ndarray] = {}
    template_area: dict[tuple[str, str], float] = {}
    expected_qty_by_size: dict[str, dict[str, int]] = defaultdict(dict)
    size_total_area: dict[str, float] = defaultdict(float)

    for idx, pc in enumerate(pieces_raw):
        if not isinstance(pc, dict):
            errors.append(f"Input pieces[{idx}] không phải object.")
            continue
        pid = str(pc.get("id", "")).strip()
        sz = str(pc.get("size", "")).strip()
        qty = pc.get("quantity")
        verts = pc.get("vertices")
        if not pid or not sz or not isinstance(qty, int) or isinstance(qty, bool) or qty <= 0:
            errors.append(f"Input pieces[{idx}] sai id/size/quantity.")
            continue
        if not isinstance(verts, list) or len(verts) < 3:
            errors.append(f"Input pieces[{idx}] ({sz}/{pid}) có ít hơn 3 đỉnh.")
            continue
        try:
            arr = np.asarray(verts, dtype=np.float64)
        except Exception:
            errors.append(f"Input pieces[{idx}] ({sz}/{pid}) chứa tọa độ không hợp lệ.")
            continue
        if arr.ndim != 2 or arr.shape[1] != 2 or not np.all(np.isfinite(arr)):
            errors.append(f"Input pieces[{idx}] ({sz}/{pid}) chứa đỉnh không hữu hạn.")
            continue

        key = (sz, pid)
        templates[key] = arr
        area = float(Polygon(arr).area)
        template_area[key] = area
        expected_qty_by_size[sz][pid] = expected_qty_by_size[sz].get(pid, 0) + qty
        size_total_area[sz] += area * qty

    order: dict[str, int] = {}
    for s, q in order_raw.items():
        if isinstance(q, bool) or not isinstance(q, int) or q < 0:
            errors.append(f"Input order['{s}'] không phải số nguyên >= 0.")
        elif q > 0:
            order[str(s)] = int(q)

    if errors:
        return ValidationReport(valid=False, status="FAIL", errors=errors)

    # ------------------------------------------------------------------
    # 1. Output Schema Integrity (Strict Official PDF Section 3.2/3.3 Format)
    # ------------------------------------------------------------------
    if not isinstance(out, dict):
        errors.append("Output không phải JSON object.")
        return ValidationReport(valid=False, status="FAIL", errors=errors)

    expected_root_keys = {"markers", "placements"}
    extra_root = set(out.keys()) - expected_root_keys
    if extra_root:
        errors.append(
            f"Output JSON sai format đề: dư khóa gốc không hợp lệ {sorted(extra_root)} (chỉ được có {sorted(expected_root_keys)})."
        )

    markers_raw = out.get("markers")
    placements_raw = out.get("placements")
    if not isinstance(markers_raw, list) or len(markers_raw) == 0:
        errors.append("Output thiếu danh sách `markers` hoặc rỗng.")
        return ValidationReport(valid=False, status="FAIL", errors=errors)
    if not isinstance(placements_raw, list) or len(placements_raw) == 0:
        errors.append("Output thiếu danh sách `placements` hoặc rỗng.")
        return ValidationReport(valid=False, status="FAIL", errors=errors)

    expected_marker_keys = {"marker_id", "spreads"}
    markers_by_id: dict[int, list[int]] = {}
    marker_order_ids: list[int] = []
    for i, m in enumerate(markers_raw):
        if not isinstance(m, dict):
            errors.append(f"markers[{i}] không phải object.")
            continue
        if set(m.keys()) != expected_marker_keys:
            errors.append(
                f"markers[{i}] sai format đề: keys={sorted(m.keys())} != {sorted(expected_marker_keys)}."
            )
        mid = m.get("marker_id")
        spreads = m.get("spreads")
        if isinstance(mid, bool) or not isinstance(mid, int) or mid <= 0:
            errors.append(f"markers[{i}].marker_id={mid!r} phải là số nguyên dương.")
            continue
        if mid in markers_by_id:
            errors.append(f"marker_id={mid} bị trùng lặp trong `markers`.")
            continue
        if not isinstance(spreads, list) or len(spreads) == 0:
            errors.append(f"Marker #{mid}: `spreads` rỗng hoặc không phải danh sách.")
            continue
        parsed_spreads: list[int] = []
        for s_idx, sp in enumerate(spreads):
            if isinstance(sp, bool) or not isinstance(sp, int) or sp <= 0:
                errors.append(f"Marker #{mid}: spreads[{s_idx}]={sp!r} phải là số nguyên dương.")
                continue
            if max_plies is not None and sp > max_plies:
                errors.append(
                    f"Marker #{mid}: bàn trải #{s_idx + 1} có {sp} lớp > giới hạn max_plies={max_plies}."
                )
            parsed_spreads.append(int(sp))
        markers_by_id[mid] = parsed_spreads
        marker_order_ids.append(mid)

    # Group placements by marker_id (and enforce exact official PDF placement schema)
    expected_pl_keys = {"marker_id", "set_id", "size", "piece_id", "vertices"}
    pls_by_marker: dict[int, list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    for idx, pl in enumerate(placements_raw):
        if not isinstance(pl, dict):
            errors.append(f"placements[{idx}] không phải object.")
            continue
        if set(pl.keys()) != expected_pl_keys:
            errors.append(
                f"placements[{idx}] sai format đề: keys={sorted(pl.keys())} != {sorted(expected_pl_keys)}."
            )
        mid = pl.get("marker_id")
        if isinstance(mid, bool) or not isinstance(mid, int) or mid not in markers_by_id:
            errors.append(f"placements[{idx}].marker_id={mid!r} không tồn tại trong `markers`.")
            continue
        pls_by_marker[mid].append((idx, pl))

    for mid in marker_order_ids:
        if not pls_by_marker.get(mid):
            errors.append(f"Marker #{mid} không có bất kỳ chi tiết nào trong `placements`.")

    # ------------------------------------------------------------------
    # 2. Per-Marker Geometry, Bounds, Overlaps, Orientation, Completeness
    # ------------------------------------------------------------------
    produced_by_size: Counter[str] = Counter()
    marker_details: list[dict[str, Any]] = []
    max_vertex_err_global = 0.0

    total_fabric_mm_plies = 0.0
    total_piece_area_all_plies_mm2 = 0.0
    total_fabric_area_all_plies_mm2 = 0.0
    per_size_fabric_alloc_m: dict[str, float] = defaultdict(float)

    for mid in marker_order_ids:
        spreads = markers_by_id[mid]
        plies_m = sum(spreads)
        m_items = pls_by_marker.get(mid, [])

        polys: list[Polygon] = []
        shrunk_polys: list[Polygon] = []
        poly_meta: list[dict[str, Any]] = []

        sets_sizes: dict[int, set[str]] = defaultdict(set)
        sets_piece_counts: dict[int, Counter[str]] = defaultdict(Counter)
        sets_angle_sets: dict[int, list[set[int]]] = defaultdict(list)

        marker_max_x = 0.0
        marker_piece_area_mm2 = 0.0
        marker_errors_start = len(errors)

        for orig_idx, pl in m_items:
            sid = pl.get("set_id")
            sz = str(pl.get("size", "")).strip()
            pid = str(pl.get("piece_id", "")).strip()
            verts = pl.get("vertices")

            if isinstance(sid, bool) or not isinstance(sid, int) or sid <= 0:
                errors.append(f"Marker #{mid} placement[{orig_idx}]: set_id={sid!r} không hợp lệ.")
                continue
            if (sz, pid) not in templates:
                errors.append(
                    f"Marker #{mid} placement[{orig_idx}]: chi tiết ({sz}, '{pid}') không có trong input."
                )
                continue
            if not isinstance(verts, list) or len(verts) < 3:
                errors.append(
                    f"Marker #{mid} ({sz}-set{sid}-{pid}): `vertices` không hợp lệ (<3 đỉnh)."
                )
                continue
            try:
                q_arr = np.asarray(verts, dtype=np.float64)
            except Exception:
                errors.append(f"Marker #{mid} ({sz}-set{sid}-{pid}): tọa độ không phải số.")
                continue
            if q_arr.ndim != 2 or q_arr.shape[1] != 2 or not np.all(np.isfinite(q_arr)):
                errors.append(f"Marker #{mid} ({sz}-set{sid}-{pid}): chứa NaN/Inf hoặc sai dạng [x,y].")
                continue

            # 2a. Bounds check (fabric [0, W] & x >= 0 & optional max_table_length)
            min_x = float(np.min(q_arr[:, 0]))
            max_x = float(np.max(q_arr[:, 0]))
            min_y = float(np.min(q_arr[:, 1]))
            max_y = float(np.max(q_arr[:, 1]))
            if max_x > marker_max_x:
                marker_max_x = max_x

            if min_x < -eps:
                errors.append(
                    f"Marker #{mid} ({sz}-set{sid}-{pid}): tràn biên trái x={min_x:.4f} < -{eps}."
                )
            if min_y < -eps or max_y > W + eps:
                errors.append(
                    f"Marker #{mid} ({sz}-set{sid}-{pid}): tràn khổ vải y=[{min_y:.4f}, {max_y:.4f}] ngoài [0, {W}]."
                )
            if max_table_length is not None and max_x > max_table_length + eps:
                errors.append(
                    f"Marker #{mid} ({sz}-set{sid}-{pid}): vượt chiều dài bàn cắt x={max_x:.4f} > {max_table_length} + {eps}."
                )

            # 2b. Rigid transform & No-Flip check (0° or 180°, exact vertex order)
            p_arr = templates[(sz, pid)]
            allowed_angles, v_err, diag = check_rigid_0_or_180(p_arr, q_arr, eps=eps)
            if math.isfinite(v_err):
                max_vertex_err_global = max(max_vertex_err_global, v_err)
            if not allowed_angles:
                errors.append(f"Marker #{mid} ({sz}-set{sid}-{pid}): {diag}.")
            else:
                if orientation_mode == "all_one_way" and 0 not in allowed_angles:
                    errors.append(
                        f"Marker #{mid} ({sz}-set{sid}-{pid}): vi phạm chế độ `all_one_way` (đặt góc 180°)."
                    )
                sets_angle_sets[sid].append(allowed_angles)

            # 2c. Polygon validity & prepare for STRtree overlap check
            poly = Polygon(q_arr)
            if not poly.is_valid:
                poly = poly.buffer(0)
            shrunk = poly.buffer(-eps * 0.5, join_style=2)
            polys.append(poly)
            shrunk_polys.append(shrunk)
            poly_meta.append(
                {"orig_idx": orig_idx, "set_id": sid, "size": sz, "piece_id": pid}
            )

            marker_piece_area_mm2 += template_area[(sz, pid)]
            sets_sizes[sid].add(sz)
            sets_piece_counts[sid][pid] += 1

        # 2d. Marker table length limit check
        if max_table_length is not None and marker_max_x > max_table_length + eps:
            errors.append(
                f"Marker #{mid}: chiều dài sơ đồ L={marker_max_x:.3f} mm > giới hạn max_table_length={max_table_length} mm."
            )

        # 2e. Max sets per marker check
        num_unique_sets = len(sets_sizes)
        if max_sets_per_marker is not None and num_unique_sets > max_sets_per_marker:
            errors.append(
                f"Marker #{mid}: có {num_unique_sets} bộ > giới hạn max_sets_per_marker={max_sets_per_marker}."
            )

        # 2f. per_set_one_way orientation consistency check
        if orientation_mode == "per_set_one_way":
            for sid, angle_sets in sorted(sets_angle_sets.items()):
                if not angle_sets:
                    continue
                common = set.intersection(*angle_sets)
                if not common:
                    errors.append(
                        f"Marker #{mid} set_id={sid}: vi phạm `per_set_one_way` (các chi tiết cùng bộ không cùng hướng 0°/180°)."
                    )

        # 2g. Set completeness check (no split/missing/extra pieces)
        marker_ratio: Counter[str] = Counter()
        for sid in sorted(sets_sizes.keys()):
            sz_set = sets_sizes[sid]
            if len(sz_set) != 1:
                errors.append(
                    f"Marker #{mid} set_id={sid}: trộn lẫn nhiều cỡ {sorted(sz_set)} trong cùng 1 set_id."
                )
                continue
            sz = next(iter(sz_set))
            marker_ratio[sz] += 1
            expected_map = expected_qty_by_size.get(sz, {})
            actual_map = sets_piece_counts[sid]
            for pid, exp_q in expected_map.items():
                got_q = actual_map.get(pid, 0)
                if got_q != exp_q:
                    errors.append(
                        f"Marker #{mid} set_id={sid} (cỡ {sz}): chi tiết '{pid}' có {got_q}/{exp_q} miếng."
                    )
            for pid, got_q in actual_map.items():
                if pid not in expected_map:
                    errors.append(
                        f"Marker #{mid} set_id={sid} (cỡ {sz}): dư chi tiết lạ '{pid}' ({got_q} miếng)."
                    )

        # 2h. Pairwise no-overlap check using STRtree
        if len(polys) >= 2:
            tree = STRtree(polys)
            checked_pairs: set[tuple[int, int]] = set()
            for i, poly_i in enumerate(polys):
                cand_idxs = tree.query(poly_i, predicate="intersects")
                for j_raw in cand_idxs:
                    j = int(j_raw)
                    if j <= i:
                        continue
                    pair_key = (i, j)
                    if pair_key in checked_pairs:
                        continue
                    checked_pairs.add(pair_key)
                    is_viol, ov_area = _check_pair_overlap(
                        poly_i, polys[j], shrunk_polys[i], shrunk_polys[j], eps=eps
                    )
                    if is_viol:
                        ma, mb = poly_meta[i], poly_meta[j]
                        overlap_violations.append(
                            {
                                "marker_id": mid,
                                "piece_a": f"{ma['size']}-set{ma['set_id']}-{ma['piece_id']}",
                                "piece_b": f"{mb['size']}-set{mb['set_id']}-{mb['piece_id']}",
                                "overlap_area_mm2": round(ov_area, 4),
                            }
                        )
                        errors.append(
                            f"Marker #{mid}: chồng lấn > {eps} mm giữa "
                            f"{ma['size']}-set{ma['set_id']}-{ma['piece_id']} và "
                            f"{mb['size']}-set{mb['set_id']}-{mb['piece_id']} "
                            f"(diện tích giao={ov_area:.3f} mm²)."
                        )

        # Accumulate order counts & marker metrics
        for sz, cnt in marker_ratio.items():
            produced_by_size[sz] += cnt * plies_m

        length_m = marker_max_x / 1000.0
        fabric_m = length_m * plies_m
        marker_eff_pct = (
            (marker_piece_area_mm2 / (marker_max_x * W) * 100.0)
            if marker_max_x > 0 and W > 0
            else 0.0
        )

        total_fabric_mm_plies += marker_max_x * plies_m
        total_piece_area_all_plies_mm2 += marker_piece_area_mm2 * plies_m
        total_fabric_area_all_plies_mm2 += (marker_max_x * W) * plies_m

        # Proportional per-size fabric allocation within this marker (Section 3.2)
        if marker_piece_area_mm2 > 0:
            for sz, cnt in marker_ratio.items():
                sz_area_in_m = cnt * size_total_area.get(sz, 0.0)
                per_size_fabric_alloc_m[sz] += fabric_m * (sz_area_in_m / marker_piece_area_mm2)

        marker_details.append(
            {
                "marker_id": mid,
                "ratio": {s: int(marker_ratio[s]) for s in sort_sizes(list(marker_ratio.keys()))},
                "total_sets": num_unique_sets,
                "spreads": list(spreads),
                "num_spreads": len(spreads),
                "total_plies": plies_m,
                "length_mm": round(marker_max_x, 3),
                "length_m": round(length_m, 4),
                "fabric_m": round(fabric_m, 4),
                "pieces_area_mm2": round(marker_piece_area_mm2, 2),
                "efficiency_pct": round(marker_eff_pct, 4),
                "valid": len(errors) == marker_errors_start,
            }
        )

    # ------------------------------------------------------------------
    # 3. Exact Order Match (Zero Surplus, Zero Deficit)
    # ------------------------------------------------------------------
    all_sizes = sort_sizes(list(set(order.keys()) | set(produced_by_size.keys())))
    order_check: dict[str, dict[str, int]] = {}
    for sz in all_sizes:
        req = int(order.get(sz, 0))
        got = int(produced_by_size.get(sz, 0))
        diff = got - req
        order_check[sz] = {"required": req, "produced": got, "diff": diff}
        if diff != 0:
            kind = "thừa" if diff > 0 else "thiếu"
            errors.append(
                f"Sai đơn hàng cỡ {sz}: cần {req}, cắt được {got} ({kind} {abs(diff)} sản phẩm)."
            )

    # ------------------------------------------------------------------
    # 4. All 8 Mandatory Official Metrics
    # ------------------------------------------------------------------
    total_order = sum(order.values())
    num_markers = len(marker_details)
    num_spreads = sum(m["num_spreads"] for m in marker_details)
    max_marker_length_mm = max((m["length_mm"] for m in marker_details), default=0.0)
    max_marker_length_m = max_marker_length_mm / 1000.0
    total_fabric_m = total_fabric_mm_plies / 1000.0
    overall_eff_pct = (
        (total_piece_area_all_plies_mm2 / total_fabric_area_all_plies_mm2 * 100.0)
        if total_fabric_area_all_plies_mm2 > 0
        else 0.0
    )
    avg_norm_m = (total_fabric_m / total_order) if total_order > 0 else 0.0
    per_size_norm_m = {
        sz: round(per_size_fabric_alloc_m.get(sz, 0.0) / order[sz], 5)
        for sz in sort_sizes(list(order.keys()))
    }
    net_piece_linear_m = (
        total_piece_area_all_plies_mm2 / (W * 1000.0) if W > 0 else 0.0
    )
    waste_fabric_m = max(0.0, total_fabric_m - net_piece_linear_m)

    metrics = {
        "num_markers": num_markers,
        "num_spreads": num_spreads,
        "marker_lengths_m": [round(m["length_m"], 4) for m in marker_details],
        "marker_efficiencies_pct": [round(m["efficiency_pct"], 2) for m in marker_details],
        "max_marker_length_mm": round(max_marker_length_mm, 3),
        "max_marker_length_m": round(max_marker_length_m, 4),
        "overall_efficiency_pct": round(overall_eff_pct, 4),
        "total_fabric_m": round(total_fabric_m, 4),
        "avg_norm_m_per_unit": round(avg_norm_m, 5),
        "per_size_norm_m_per_unit": per_size_norm_m,
        "waste_fabric_m": round(waste_fabric_m, 4),
        "runtime_seconds": round(float(runtime_seconds), 4),
        "runtime_minutes": round(float(runtime_seconds) / 60.0, 5),
        # Exact area sums for exact Competition Score aggregation across mixed-W datasets
        "W_mm": W,
        "total_order": total_order,
        "total_piece_area_all_plies_mm2": total_piece_area_all_plies_mm2,
        "total_fabric_area_all_plies_mm2": total_fabric_area_all_plies_mm2,
    }

    is_valid = len(errors) == 0
    return ValidationReport(
        valid=is_valid,
        status="PASS" if is_valid else "FAIL",
        errors=errors,
        metrics=metrics,
        marker_details=marker_details,
        order_check=order_check,
        max_vertex_error_mm=max_vertex_err_global,
        overlap_violations=overlap_violations,
    )
