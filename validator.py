#!/usr/bin/env python3
"""Independent validator and 8-KPI calculator for the IT Hackathon 2026 Finals
(Cutting Plan + 0/180-degree Strip-Packing Marker Nesting).

Written strictly from the official contest statement (Sections 1-7).
Supports Shapely (fast STRtree + exact polygon ops) with a pure-Python fallback.

CLI usage:
  python validator.py input.json output.json \
      [--mode free_180|set_one_way|all_one_way] \
      [--max-plies N] [--max-sets N] [--max-table-len MM] \
      [--piece-angles '{"R1":0,"S:R2":180}'] \
      [--single-marker] [--strict] [--elapsed-sec S]
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import json
import math
import sys
from typing import Any

try:
    from shapely import STRtree
    from shapely.geometry import Point as _ShPoint, Polygon as _ShPolygon
    _HAS_SHAPELY = True
except ImportError:
    _HAS_SHAPELY = False

DEFAULT_TOL = 0.01  # Section 6: 0.01 mm tolerance for vertices, overlap, fabric bounds
VALID_MODES = ("all_one_way", "set_one_way", "free_180")


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _poly_area_signed(verts: list[list[float]] | list[tuple[float, float]]) -> float:
    s = 0.0
    n = len(verts)
    for i in range(n):
        x1, y1 = verts[i]
        x2, y2 = verts[(i + 1) % n]
        s += x1 * y2 - x2 * y1
    return 0.5 * s


def _poly_area(verts: list[list[float]] | list[tuple[float, float]]) -> float:
    return abs(_poly_area_signed(verts))


def _bbox(verts: list[list[float]] | list[tuple[float, float]]) -> tuple[float, float, float, float]:
    xs = [p[0] for p in verts]
    ys = [p[1] for p in verts]
    return min(xs), min(ys), max(xs), max(ys)


def _check_rigid_0_or_180(
    orig: list[list[float]],
    placed: list[list[float]],
    tol: float,
) -> tuple[int | None, float, tuple[float, float]]:
    """Verify `placed` is an exact 0-deg or 180-deg rigid copy of `orig`
    preserving vertex count and vertex order (no mirroring, no scaling).

    Section 5:
      theta = 0°:   x' = tx + x,  y' = ty + y
      theta = 180°: x' = tx - x,  y' = ty - y

    Returns (angle_deg_or_None, max_vertex_err, (tx, ty)).
    """
    n = len(orig)
    if len(placed) != n or n < 3:
        return None, math.inf, (0.0, 0.0)

    # Fit translation for 0 deg
    tx0 = sum(q[0] - p[0] for p, q in zip(orig, placed)) / n
    ty0 = sum(q[1] - p[1] for p, q in zip(orig, placed)) / n
    err0 = max(math.hypot(q[0] - (tx0 + p[0]), q[1] - (ty0 + p[1])) for p, q in zip(orig, placed))

    # Fit translation for 180 deg
    tx1 = sum(q[0] + p[0] for p, q in zip(orig, placed)) / n
    ty1 = sum(q[1] + p[1] for p, q in zip(orig, placed)) / n
    err1 = max(math.hypot(q[0] - (tx1 - p[0]), q[1] - (ty1 - p[1])) for p, q in zip(orig, placed))

    if err0 <= err1:
        return (0 if err0 <= tol else None), err0, (tx0, ty0)
    return (180 if err1 <= tol else None), err1, (tx1, ty1)


# ---------- Pure-Python polygon overlap fallback ----------

def _point_seg_dist(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    ex, ey = bx - ax, by - ay
    e2 = ex * ex + ey * ey
    if e2 <= 1e-18:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * ex + (py - ay) * ey) / e2))
    return math.hypot(px - (ax + t * ex), py - (ay + t * ey))


def _point_boundary_dist(px: float, py: float, poly: list[tuple[float, float]]) -> float:
    best = math.inf
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        d = _point_seg_dist(px, py, ax, ay, bx, by)
        if d < best:
            best = d
    return best


def _point_in_poly_strict(px: float, py: float, poly: list[tuple[float, float]]) -> bool:
    inside = False
    n = len(poly)
    for i in range(n):
        ax, ay = poly[i]
        bx, by = poly[(i + 1) % n]
        if (ay > py) != (by > py):
            x_int = ax + (bx - ax) * (py - ay) / (by - ay)
            if px < x_int:
                inside = not inside
    return inside


def _seg_proper_intersect(
    a: tuple[float, float], b: tuple[float, float],
    c: tuple[float, float], d: tuple[float, float],
) -> tuple[float, float] | None:
    ax, ay = a
    bx, by = b
    cx, cy = c
    dx, dy = d
    rx, ry = bx - ax, by - ay
    sx, sy = dx - cx, dy - cy
    denom = rx * sy - ry * sx
    if abs(denom) <= 1e-12:
        return None
    qpx, qpy = cx - ax, cy - ay
    t = (qpx * sy - qpy * sx) / denom
    u = (qpx * ry - qpy * rx) / denom
    if 1e-9 < t < 1.0 - 1e-9 and 1e-9 < u < 1.0 - 1e-9:
        return (ax + t * rx, ay + t * ry)
    return None


def _pure_overlap_exceeds_tol(
    pa: list[tuple[float, float]],
    pb: list[tuple[float, float]],
    tol: float,
) -> tuple[bool, float]:
    """Pure-Python exact/conservative overlap check: returns (violates, approx_depth_mm).
    Checks:
      1. Any vertex of A strictly inside B with boundary distance > tol (and vice versa).
      2. Interior probe points of A inside B (centroid + inward-offset edge midpoints) and
         vice versa — catches identical/coincident and collinearly overlapping polygons.
      3. Edge-edge crossings — catches cross/scissor overlap with no vertex inside.
    """
    max_depth = 0.0
    sign_a = 1.0 if _poly_area_signed(pa) >= 0.0 else -1.0
    sign_b = 1.0 if _poly_area_signed(pb) >= 0.0 else -1.0

    # 1. Vertex penetration
    for src, dst in ((pa, pb), (pb, pa)):
        for vx, vy in src:
            if _point_in_poly_strict(vx, vy, dst):
                d = _point_boundary_dist(vx, vy, dst)
                if d > max_depth:
                    max_depth = d
                if d > tol:
                    return True, d

    # 2. Interior probe points (handles identical/coincident & collinear-edge overlaps)
    probe_steps = (0.5 * tol + 1e-4, tol + 1e-3, max(2.0 * tol, 0.05))
    for src, dst, sgn in ((pa, pb, sign_a), (pb, pa, sign_b)):
        ns = len(src)
        cx = sum(p[0] for p in src) / ns
        cy = sum(p[1] for p in src) / ns
        if _point_in_poly_strict(cx, cy, src) and _point_in_poly_strict(cx, cy, dst):
            da = _point_boundary_dist(cx, cy, src)
            db = _point_boundary_dist(cx, cy, dst)
            eff = 2.0 * min(da, db)
            if eff > max_depth:
                max_depth = eff
            if eff > tol:
                return True, eff
        for i in range(ns):
            p0, p1 = src[i], src[(i + 1) % ns]
            mx, my = 0.5 * (p0[0] + p1[0]), 0.5 * (p0[1] + p1[1])
            if _point_in_poly_strict(mx, my, dst):
                d = _point_boundary_dist(mx, my, dst)
                if d > max_depth:
                    max_depth = d
                if d > tol:
                    return True, d
            ex, ey = p1[0] - p0[0], p1[1] - p0[1]
            el = math.hypot(ex, ey)
            if el <= 1e-12:
                continue
            nx, ny = sgn * (-ey / el), sgn * (ex / el)
            for step in probe_steps:
                px, py = mx + nx * step, my + ny * step
                if _point_in_poly_strict(px, py, src) and _point_in_poly_strict(px, py, dst):
                    da = _point_boundary_dist(px, py, src)
                    db = _point_boundary_dist(px, py, dst)
                    eff = 2.0 * min(da, db)
                    if eff > max_depth:
                        max_depth = eff
                    if eff > tol:
                        return True, eff

    # 3. Edge-edge crossings (handles cross/scissor overlap with no vertex inside).
    na, nb = len(pa), len(pb)
    for i in range(na):
        a0, a1 = pa[i], pa[(i + 1) % na]
        aminx, amaxx = (a0[0], a1[0]) if a0[0] <= a1[0] else (a1[0], a0[0])
        aminy, amaxy = (a0[1], a1[1]) if a0[1] <= a1[1] else (a1[1], a0[1])
        hits: list[float] = []
        ax, ay = a0
        rx, ry = a1[0] - ax, a1[1] - ay
        r2 = rx * rx + ry * ry
        if r2 <= 1e-18:
            continue
        for j in range(nb):
            b0, b1 = pb[j], pb[(j + 1) % nb]
            if max(b0[0], b1[0]) < aminx - 1e-9 or min(b0[0], b1[0]) > amaxx + 1e-9:
                continue
            if max(b0[1], b1[1]) < aminy - 1e-9 or min(b0[1], b1[1]) > amaxy + 1e-9:
                continue
            pt = _seg_proper_intersect(a0, a1, b0, b1)
            if pt is not None:
                t = ((pt[0] - ax) * rx + (pt[1] - ay) * ry) / r2
                hits.append(t)
        if len(hits) >= 2:
            hits.sort()
            el = math.sqrt(r2)
            nx, ny = sign_a * (-ry / el), sign_a * (rx / el)
            for k in range(len(hits) - 1):
                tm = 0.5 * (hits[k] + hits[k + 1])
                mx, my = ax + tm * rx, ay + tm * ry
                if _point_in_poly_strict(mx, my, pb):
                    d = _point_boundary_dist(mx, my, pb)
                    if d > max_depth:
                        max_depth = d
                    if d > tol:
                        return True, d
                    for step in (0.5 * tol + 1e-4, tol):
                        px, py = mx + nx * step, my + ny * step
                        if _point_in_poly_strict(px, py, pa) and _point_in_poly_strict(px, py, pb):
                            da = _point_boundary_dist(px, py, pa)
                            db = _point_boundary_dist(px, py, pb)
                            eff = 2.0 * min(da, db)
                            if eff > max_depth:
                                max_depth = eff
                            if eff > tol:
                                return True, eff

    return (max_depth > tol), max_depth


def _shapely_overlap_exceeds_tol(
    ga: Any,
    gb: Any,
    ea: Any,
    eb: Any,
    pa: list[tuple[float, float]],
    pb: list[tuple[float, float]],
    tol: float,
) -> tuple[bool, float]:
    """Exact Shapely overlap check against tolerance `tol` mm.
    - Touching polygons (intersection area <= 1e-9): valid (0.0).
    - Two-sided erosion `ga.buffer(-tol/2)` vs `gb.buffer(-tol/2)`: detects any overlap slab
      of thickness > `tol` (even scissor-crossing edges with zero vertices inside!).
    - Vertex penetration check: detects any sharp corner poking > `tol` into the other polygon.
    """
    if not ga.intersects(gb):
        return False, 0.0
    inter = ga.intersection(gb)
    if inter.is_empty or inter.area <= 1e-9:
        return False, 0.0
    if tol <= 1e-9:
        return True, inter.area

    # Two-sided erosion check (exact for slab penetration > tol).
    if not ea.is_empty and not eb.is_empty and ea.intersects(eb):
        eint = ea.intersection(eb)
        if not eint.is_empty and eint.area > 1e-9:
            return True, max(tol + 1e-4, inter.area)

    # Sharp-tip vertex penetration check.
    for verts, target in ((pa, gb), (pb, ga)):
        tb = target.boundary
        for vx, vy in verts:
            pt = _ShPoint(vx, vy)
            if target.contains(pt):
                d = tb.distance(pt)
                if d > tol:
                    return True, d

    return False, 0.0


def _resolve_locked_angle(
    piece_angles: dict[str, int] | None,
    size: str,
    piece_id: str,
) -> int | None:
    if not piece_angles:
        return None
    for key in (f"{size}:{piece_id}", f"{piece_id}:{size}", piece_id):
        if key in piece_angles:
            val = piece_angles[key]
            if val in (0, 180):
                return int(val)
    return None


def validate_cutting_plan(
    inp: dict[str, Any],
    out: dict[str, Any],
    *,
    mode: str = "free_180",
    max_plies: int | None = None,
    max_sets: int | None = None,
    max_table_len: float | None = None,
    piece_angles: dict[str, int] | None = None,
    check_order: bool = True,
    tol: float = DEFAULT_TOL,
    elapsed_sec: float = 0.0,
    force_pure_python: bool = False,
) -> dict[str, Any]:
    """Validate an output Cutting Plan (or single marker when `check_order=False`)
    against all rules in Sections 1-7 and compute all 8 official KPIs.

    Returns a JSON-serializable dict with:
      - valid: bool
      - errors: list[str]
      - missing_pieces: list[dict]   # live completeness report for UI
      - overlaps: list[dict]         # overlapping pairs for UI highlighting
      - out_of_bounds: list[dict]    # OOB placements for UI highlighting
      - kpis: dict                   # all 8 official KPIs + raw areas/lengths
      - markers_summary: list[dict]  # per-marker ratio, spreads, length, util
      - produced_order: dict[str, int]
    """
    errors: list[str] = []
    missing_pieces: list[dict[str, Any]] = []
    overlaps: list[dict[str, Any]] = []
    out_of_bounds: list[dict[str, Any]] = []

    if mode not in VALID_MODES:
        return {
            "valid": False,
            "errors": [f"Invalid orientation mode {mode!r}; expected one of {VALID_MODES}"],
            "missing_pieces": [],
            "overlaps": [],
            "out_of_bounds": [],
            "kpis": {},
            "markers_summary": [],
            "produced_order": {},
        }

    if mode == "free_180" and piece_angles:
        for pk, pv in piece_angles.items():
            if not _is_int(pv) or pv not in (0, 180):
                errors.append(f"Invalid locked angle for {pk!r}: {pv!r} (must be 0 or 180)")

    # --- Parse input ---
    if not isinstance(inp, dict) or "W" not in inp or "order" not in inp or "pieces" not in inp:
        return {
            "valid": False,
            "errors": ["Input JSON missing required keys: W, order, pieces"],
            "missing_pieces": [], "overlaps": [], "out_of_bounds": [],
            "kpis": {}, "markers_summary": [], "produced_order": {},
        }

    W = float(inp["W"])
    if not (_is_num(W) and W > 0):
        errors.append(f"Invalid fabric width W={W}")

    raw_order = inp["order"]
    order: dict[str, int] = {}
    for sz, qty in raw_order.items():
        if not _is_int(qty) or qty < 0:
            errors.append(f"Invalid order quantity for size {sz}: {qty}")
        elif qty > 0:
            order[str(sz)] = int(qty)

    # Index piece templates by (size, id)
    piece_templates: dict[tuple[str, str], dict[str, Any]] = {}
    required_by_size: dict[str, dict[str, int]] = defaultdict(dict)
    area_by_piece: dict[tuple[str, str], float] = {}
    area_by_size: dict[str, float] = defaultdict(float)

    for idx, p in enumerate(inp["pieces"]):
        sz = str(p["size"])
        pid = str(p["id"])
        qty = p["quantity"]
        verts = p["vertices"]
        key = (sz, pid)
        if key in piece_templates:
            errors.append(f"Duplicate input piece ({sz}, {pid})")
            continue
        if not _is_int(qty) or qty <= 0:
            errors.append(f"Input piece #{idx} ({sz}, {pid}) invalid quantity {qty}")
            continue
        a = _poly_area(verts)
        if a <= 0:
            errors.append(f"Input piece #{idx} ({sz}, {pid}) has non-positive area")
            continue
        piece_templates[key] = p
        required_by_size[sz][pid] = qty
        area_by_piece[key] = a
        area_by_size[sz] += a * qty

    for sz in order:
        if sz not in required_by_size or not required_by_size[sz]:
            errors.append(f"Input order requires size {sz} but no pieces exist for it")

    # --- Parse output structure ---
    if not isinstance(out, dict) or "markers" not in out or "placements" not in out:
        errors.append("Output JSON missing required keys: markers, placements")
        return {
            "valid": False, "errors": errors, "missing_pieces": [],
            "overlaps": [], "out_of_bounds": [], "kpis": {},
            "markers_summary": [], "produced_order": {},
        }

    if not isinstance(out["markers"], list) or not isinstance(out["placements"], list):
        errors.append("Output markers and placements must be lists")
        return {
            "valid": False, "errors": errors, "missing_pieces": [],
            "overlaps": [], "out_of_bounds": [], "kpis": {},
            "markers_summary": [], "produced_order": {},
        }

    if not out["markers"]:
        errors.append("Output markers list is empty")

    markers_map: dict[int, list[int]] = {}
    marker_order_ids: list[int] = []
    for mi, m in enumerate(out["markers"]):
        if not isinstance(m, dict) or "marker_id" not in m or "spreads" not in m:
            errors.append(f"Marker #{mi} missing marker_id or spreads")
            continue
        mid = m["marker_id"]
        spreads = m["spreads"]
        if not _is_int(mid):
            errors.append(f"Marker #{mi} marker_id={mid!r} is not an integer")
            continue
        if mid in markers_map:
            errors.append(f"Duplicate marker_id={mid}")
            continue
        if not isinstance(spreads, list) or not spreads:
            errors.append(f"Marker {mid} spreads must be a non-empty list of positive integers")
            continue
        bad_spread_type = False
        for si, sp in enumerate(spreads):
            if not _is_int(sp) or sp <= 0:
                errors.append(f"Marker {mid} spread #{si}={sp!r} must be a positive integer")
                bad_spread_type = True
            elif max_plies is not None and sp > max_plies:
                errors.append(f"Marker {mid} spread #{si}={sp} exceeds max_plies={max_plies}")
        if not bad_spread_type:
            markers_map[mid] = list(spreads)
            marker_order_ids.append(mid)

    # --- Validate placements ---
    use_shapely = _HAS_SHAPELY and not force_pure_python
    by_marker: dict[int, list[dict[str, Any]]] = defaultdict(list)

    for k, pl in enumerate(out["placements"]):
        if not isinstance(pl, dict):
            errors.append(f"Placement #{k} is not an object")
            continue
        for req_k in ("marker_id", "set_id", "size", "piece_id", "vertices"):
            if req_k not in pl:
                errors.append(f"Placement #{k} missing key {req_k!r}")
                break
        else:
            mid = pl["marker_id"]
            sid = pl["set_id"]
            sz = str(pl["size"])
            pid = str(pl["piece_id"])
            verts = pl["vertices"]

            if not _is_int(mid) or mid not in markers_map:
                errors.append(f"Placement #{k} unknown marker_id={mid!r}")
                continue
            if not _is_int(sid):
                errors.append(f"Placement #{k} invalid set_id={sid!r}")
                continue
            key = (sz, pid)
            tpl = piece_templates.get(key)
            if tpl is None:
                errors.append(f"Placement #{k} unknown piece ({sz}, {pid})")
                continue
            if check_order and sz not in order:
                errors.append(f"Placement #{k} cuts size {sz} which is not in order")
                continue
            if (
                not isinstance(verts, list)
                or len(verts) < 3
                or any(not (isinstance(v, (list, tuple)) and len(v) == 2 and _is_num(v[0]) and _is_num(v[1])) for v in verts)
            ):
                errors.append(f"Placement #{k} invalid vertices list")
                continue

            pts = [(float(v[0]), float(v[1])) for v in verts]
            angle, v_err, _ = _check_rigid_0_or_180(tpl["vertices"], verts, tol)
            if angle is None:
                errors.append(
                    f"Placement #{k} (marker {mid}, set {sid}, {sz}:{pid}) is not a valid "
                    f"0°/180° rigid copy in input vertex order (max_err={v_err:.4f} mm > {tol})"
                )
            else:
                if mode == "all_one_way" and angle != 0:
                    errors.append(
                        f"Placement #{k} (marker {mid}, set {sid}, {sz}:{pid}) rotated 180° "
                        f"in all_one_way mode"
                    )
                if mode == "free_180":
                    locked_ang = _resolve_locked_angle(piece_angles, sz, pid)
                    if locked_ang is not None and angle != locked_ang:
                        errors.append(
                            f"Placement #{k} (marker {mid}, set {sid}, {sz}:{pid}) angle {angle}° "
                            f"violates locked angle {locked_ang}°"
                        )

            bb = _bbox(pts)
            if bb[0] < -tol or bb[1] < -tol or bb[3] > W + tol:
                msg = (
                    f"Placement #{k} (marker {mid}, set {sid}, {sz}:{pid}) outside fabric "
                    f"x=[{bb[0]:.3f},{bb[2]:.3f}], y=[{bb[1]:.3f},{bb[3]:.3f}] vs W={W}"
                )
                errors.append(msg)
                out_of_bounds.append({
                    "index": k, "marker_id": mid, "set_id": sid,
                    "size": sz, "piece_id": pid, "bbox": bb,
                })

            if use_shapely:
                geom = _ShPolygon(pts)
                if not geom.is_valid:
                    errors.append(f"Placement #{k} (marker {mid}, set {sid}, {sz}:{pid}) invalid polygon")
                eroded = geom.buffer(-0.5 * tol) if tol > 1e-9 else geom
            else:
                geom = None
                eroded = None

            by_marker[mid].append({
                "index": k,
                "set_id": sid,
                "size": sz,
                "piece_id": pid,
                "angle": angle,
                "pts": pts,
                "bb": bb,
                "geom": geom,
                "eroded": eroded,
                "area": area_by_piece[key],
            })

    # --- Per-marker checks: completeness, set_one_way, limits, overlaps, length ---
    produced_order: dict[str, int] = Counter()
    markers_summary: list[dict[str, Any]] = []
    total_piece_area_all_plies = 0.0
    total_fabric_area_all_plies = 0.0
    total_fabric_mm_all_plies = 0.0
    size_fabric_mm: dict[str, float] = defaultdict(float)
    total_spreads = 0

    for mid in marker_order_ids:
        spreads = markers_map[mid]
        plies = sum(spreads)
        total_spreads += len(spreads)
        items = by_marker.get(mid, [])

        if not items:
            errors.append(f"Marker {mid} has no placements")
            markers_summary.append({
                "marker_id": mid, "spreads": spreads, "total_plies": plies,
                "ratio": {}, "total_sets": 0, "length_mm": 0.0, "length_m": 0.0,
                "piece_area_mm2": 0.0, "util_pct": 0.0,
            })
            continue

        # 1. Marker length & cutting table limit
        marker_len_mm = max(it["bb"][2] for it in items)
        if max_table_len is not None and marker_len_mm > max_table_len + tol:
            errors.append(
                f"Marker {mid} length {marker_len_mm:.2f} mm exceeds max_table_len={max_table_len:.2f} mm"
            )

        # 2. Group by set_id -> verify single size per set, completeness, and set_one_way
        sets_items: dict[int, list[dict[str, Any]]] = defaultdict(list)
        for it in items:
            sets_items[it["set_id"]].append(it)

        ratio: dict[str, int] = Counter()
        for sid, sitems in sorted(sets_items.items()):
            sizes_in_set = {it["size"] for it in sitems}
            if len(sizes_in_set) != 1:
                errors.append(
                    f"Marker {mid} set_id={sid} mixes multiple sizes: {sorted(sizes_in_set)}"
                )
                continue
            sz = next(iter(sizes_in_set))

            # Check set_one_way: all pieces in same set must share the same 0/180 angle
            if mode == "set_one_way":
                angs = {it["angle"] for it in sitems if it["angle"] is not None}
                if len(angs) > 1:
                    errors.append(
                        f"Marker {mid} set_id={sid} ({sz}) mixes 0° and 180° in set_one_way mode"
                    )

            # Completeness check
            counts = Counter(it["piece_id"] for it in sitems)
            req = required_by_size[sz]
            set_complete = True
            for pid, need in req.items():
                have = counts.get(pid, 0)
                if have != need:
                    set_complete = False
                    errors.append(
                        f"Marker {mid} set_id={sid} ({sz}) piece {pid}: have {have}, need {need}"
                    )
                    missing_pieces.append({
                        "marker_id": mid, "set_id": sid, "size": sz,
                        "piece_id": pid, "have": have, "need": need, "diff": have - need,
                    })
            for pid, have in counts.items():
                if pid not in req:
                    set_complete = False
                    errors.append(
                        f"Marker {mid} set_id={sid} ({sz}) unexpected piece {pid} (count {have})"
                    )
                    missing_pieces.append({
                        "marker_id": mid, "set_id": sid, "size": sz,
                        "piece_id": pid, "have": have, "need": 0, "diff": have,
                    })
            if set_complete:
                ratio[sz] += 1

        total_sets_m = sum(ratio.values())
        actual_set_groups = max(total_sets_m, len(sets_items))
        if max_sets is not None and actual_set_groups > max_sets:
            errors.append(
                f"Marker {mid} has {actual_set_groups} sets, exceeding max_sets={max_sets}"
            )

        for sz, cnt in ratio.items():
            produced_order[sz] += cnt * plies

        # 3. Pairwise non-overlap check inside marker
        if use_shapely:
            geoms = [it["geom"] for it in items]
            tree = STRtree(geoms)
            for i, it_i in enumerate(items):
                g_i = it_i["geom"]
                if g_i is None or not g_i.is_valid:
                    continue
                for j_raw in tree.query(g_i):
                    j = int(j_raw)
                    if j <= i:
                        continue
                    it_j = items[j]
                    g_j = it_j["geom"]
                    if g_j is None or not g_j.is_valid:
                        continue
                    bad, depth = _shapely_overlap_exceeds_tol(
                        g_i, g_j, it_i["eroded"], it_j["eroded"],
                        it_i["pts"], it_j["pts"], tol,
                    )
                    if bad:
                        errors.append(
                            f"Marker {mid} overlap between #{it_i['index']} "
                            f"(set {it_i['set_id']} {it_i['size']}:{it_i['piece_id']}) and "
                            f"#{it_j['index']} (set {it_j['set_id']} {it_j['size']}:{it_j['piece_id']}) "
                            f"(metric={depth:.4f} > {tol})"
                        )
                        overlaps.append({
                            "marker_id": mid,
                            "a": it_i["index"], "b": it_j["index"],
                            "set_a": it_i["set_id"], "set_b": it_j["set_id"],
                            "piece_a": f"{it_i['size']}:{it_i['piece_id']}",
                            "piece_b": f"{it_j['size']}:{it_j['piece_id']}",
                            "metric": round(depth, 5),
                        })
        else:
            # Sweep-and-prune along x-axis + pure-Python exact penetration check
            order_idx = sorted(range(len(items)), key=lambda idx: items[idx]["bb"][0])
            for a_pos in range(len(order_idx)):
                i = order_idx[a_pos]
                it_i = items[i]
                bi = it_i["bb"]
                for b_pos in range(a_pos + 1, len(order_idx)):
                    j = order_idx[b_pos]
                    it_j = items[j]
                    bj = it_j["bb"]
                    if bj[0] >= bi[2]:
                        break
                    if bi[1] >= bj[3] or bj[1] >= bi[3]:
                        continue
                    bad, depth = _pure_overlap_exceeds_tol(it_i["pts"], it_j["pts"], tol)
                    if bad:
                        errors.append(
                            f"Marker {mid} overlap between #{it_i['index']} "
                            f"(set {it_i['set_id']} {it_i['size']}:{it_i['piece_id']}) and "
                            f"#{it_j['index']} (set {it_j['set_id']} {it_j['size']}:{it_j['piece_id']}) "
                            f"(depth={depth:.4f} mm > {tol})"
                        )
                        overlaps.append({
                            "marker_id": mid,
                            "a": it_i["index"], "b": it_j["index"],
                            "set_a": it_i["set_id"], "set_b": it_j["set_id"],
                            "piece_a": f"{it_i['size']}:{it_i['piece_id']}",
                            "piece_b": f"{it_j['size']}:{it_j['piece_id']}",
                            "metric": round(depth, 5),
                        })

        # 4. Accumulate marker metrics
        piece_area_m = sum(it["area"] for it in items)
        fabric_area_m = marker_len_mm * W
        util_m = (piece_area_m / fabric_area_m * 100.0) if fabric_area_m > 0 else 0.0

        total_piece_area_all_plies += piece_area_m * plies
        total_fabric_area_all_plies += fabric_area_m * plies
        total_fabric_mm_all_plies += marker_len_mm * plies

        # Section 3.2 KPI #6: allocate each marker's fabric to each size by piece area share
        if piece_area_m > 0:
            marker_size_area: dict[str, float] = defaultdict(float)
            for it in items:
                marker_size_area[it["size"]] += it["area"]
            for sz, sz_area in marker_size_area.items():
                size_fabric_mm[sz] += (marker_len_mm * plies) * (sz_area / piece_area_m)

        markers_summary.append({
            "marker_id": mid,
            "spreads": spreads,
            "total_plies": plies,
            "ratio": dict(sorted(ratio.items())),
            "total_sets": total_sets_m,
            "length_mm": round(marker_len_mm, 4),
            "length_m": round(marker_len_mm / 1000.0, 6),
            "piece_area_mm2": round(piece_area_m, 2),
            "util_pct": round(util_m, 4),
        })

    # --- Order exactness check (Section 1.2 & 6) ---
    if check_order:
        all_sizes = sorted(set(order.keys()) | set(produced_order.keys()))
        for sz in all_sizes:
            want = order.get(sz, 0)
            got = produced_order.get(sz, 0)
            if got != want:
                errors.append(f"Order mismatch for size {sz}: produced {got}, required {want}")

    # --- Compute all 8 Official KPIs (Section 3.2 & Section 7) ---
    total_products = sum(produced_order.values())
    total_fabric_m = total_fabric_mm_all_plies / 1000.0
    overall_util_pct = (
        (total_piece_area_all_plies / total_fabric_area_all_plies) * 100.0
        if total_fabric_area_all_plies > 0 else 0.0
    )
    avg_consumption = (total_fabric_m / total_products) if total_products > 0 else 0.0
    size_consumption = {
        sz: round((size_fabric_mm.get(sz, 0.0) / 1000.0) / cnt, 6)
        for sz, cnt in sorted(produced_order.items())
        if cnt > 0
    }
    waste_area_mm2 = max(0.0, total_fabric_area_all_plies - total_piece_area_all_plies)
    waste_fabric_m = (waste_area_mm2 / W) / 1000.0 if W > 0 else 0.0

    max_spread_plies = max((sp for m in markers_summary for sp in m["spreads"]), default=0)
    max_marker_sets = max((m["total_sets"] for m in markers_summary), default=0)
    max_marker_len_m = max((m["length_m"] for m in markers_summary), default=0.0)
    total_plies_all = sum(m["total_plies"] for m in markers_summary)
    avg_plies_per_spread = (total_plies_all / total_spreads) if total_spreads > 0 else 0.0

    kpis = {
        "num_markers": len(marker_order_ids),
        "num_spreads": total_spreads,
        "independent_spreads": total_spreads,  # Số bàn vải độc lập (tiêu chí phụ để cắt nhanh)
        "total_plies": total_plies_all,
        "max_spread_plies": max_spread_plies,
        "avg_plies_per_spread": round(avg_plies_per_spread, 2),
        "max_marker_sets": max_marker_sets,
        "max_marker_len_m": round(max_marker_len_m, 6),
        "marker_lengths_m": {m["marker_id"]: m["length_m"] for m in markers_summary},
        "marker_utils_pct": {m["marker_id"]: m["util_pct"] for m in markers_summary},
        "overall_util_pct": round(overall_util_pct, 4),
        "total_fabric_m": round(total_fabric_m, 6),
        "avg_consumption_m_per_unit": round(avg_consumption, 6),
        "size_consumption_m_per_unit": size_consumption,
        "waste_fabric_m": round(waste_fabric_m, 6),
        "processing_time_min": round(elapsed_sec / 60.0, 4),
        # Raw exact sums for Section 7 multi-dataset ranking
        "total_piece_area_mm2": round(total_piece_area_all_plies, 4),
        "total_fabric_area_mm2": round(total_fabric_area_all_plies, 4),
        "total_products": total_products,
    }

    return {
        "valid": len(errors) == 0,
        "backend": "shapely" if use_shapely else "pure_python",
        "mode": mode,
        "tol_mm": tol,
        "errors": errors[:50],
        "error_count": len(errors),
        "missing_pieces": missing_pieces,
        "overlaps": overlaps[:50],
        "out_of_bounds": out_of_bounds[:50],
        "produced_order": dict(sorted(produced_order.items())),
        "markers_summary": markers_summary,
        "kpis": kpis,
    }


def aggregate_multi_dataset(results: list[dict[str, Any]]) -> dict[str, Any]:
    """Section 7 multi-dataset ranking metric: sum piece areas and fabric areas
    across all valid datasets and compute one combined utilization percentage."""
    valid_res = [r for r in results if r.get("valid")]
    invalid_cnt = len(results) - len(valid_res)
    tot_piece = sum(r["kpis"]["total_piece_area_mm2"] for r in valid_res)
    tot_fabric = sum(r["kpis"]["total_fabric_area_mm2"] for r in valid_res)
    tot_len_m = sum(r["kpis"]["total_fabric_m"] for r in valid_res)
    tot_time_min = sum(r["kpis"]["processing_time_min"] for r in valid_res)
    tot_markers = sum(r["kpis"]["num_markers"] for r in valid_res)
    tot_spreads = sum(r["kpis"]["num_spreads"] for r in valid_res)
    util = (tot_piece / tot_fabric * 100.0) if tot_fabric > 0 else 0.0
    return {
        "total_datasets": len(results),
        "valid_datasets": len(valid_res),
        "invalid_datasets": invalid_cnt,
        "combined_util_pct": round(util, 4),
        "total_fabric_m": round(tot_len_m, 4),
        "total_markers": tot_markers,
        "total_independent_spreads": tot_spreads,
        "total_time_min": round(tot_time_min, 4),
    }


def main() -> None:
    p = argparse.ArgumentParser(description="IT Hackathon 2026 Finals Cutting Plan Validator")
    p.add_argument("input_json")
    p.add_argument("output_json")
    p.add_argument("--mode", choices=VALID_MODES, default="free_180")
    p.add_argument("--max-plies", type=int, default=None)
    p.add_argument("--max-sets", type=int, default=None)
    p.add_argument("--max-table-len", type=float, default=None, help="Max cutting table length (mm)")
    p.add_argument("--piece-angles", type=str, default=None, help='JSON map e.g. \'{"R1": 0, "S:R2": 180}\'')
    p.add_argument("--single-marker", action="store_true", help="Skip order total check (Requirement 1.3)")
    p.add_argument("--strict", action="store_true", help="Strict zero-overlap tolerance (1e-6 mm)")
    p.add_argument("--elapsed-sec", type=float, default=0.0)
    p.add_argument("--pure-python", action="store_true")
    a = p.parse_args()

    inp = json.loads(open(a.input_json, encoding="utf-8").read())
    out = json.loads(open(a.output_json, encoding="utf-8").read())
    pa = json.loads(a.piece_angles) if a.piece_angles else None
    res = validate_cutting_plan(
        inp,
        out,
        mode=a.mode,
        max_plies=a.max_plies,
        max_sets=a.max_sets,
        max_table_len=a.max_table_len,
        piece_angles=pa,
        check_order=not a.single_marker,
        tol=1e-6 if a.strict else DEFAULT_TOL,
        elapsed_sec=a.elapsed_sec,
        force_pure_python=a.pure_python,
    )
    print(json.dumps(res, ensure_ascii=False, indent=2))
    sys.exit(0 if res["valid"] else 1)


if __name__ == "__main__":
    main()
