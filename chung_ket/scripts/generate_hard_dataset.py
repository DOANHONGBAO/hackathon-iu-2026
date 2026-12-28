#!/usr/bin/env python3
"""Deterministic generator for the 10 Hard-Realistic Holdout Benchmark Datasets.

Creates `data/dataset-hard-realistic/` containing 10 orthogonal, industry-faithful
garment cutting & marker nesting test cases designed to prevent overfitting to the
10 official Hackathon datasets (`data/dataset-FinalHackathon-main/`):

  - 8 datasets (Cách 1 — Hybrid Real-CAD Engineering + 2 Parametric Bezier Garments):
      H1_narrow_denim_1150.json      : Real CAD 44720 on narrow 45" W=1150 mm, 5 sizes, gcd=1
      H2_sixsize_skew_coprime.json   : Real CAD 228 graded to 6 sizes XS..XXL, 28.8x skew, gcd=1
      H3_jacket_32pcs_6sizes.json    : Engineered 32-type/34-pc tailored jacket, 6 active + 3XL=0, >256 NFP types
      H4_flared_concave_dress.json   : Parametric Bezier A-line raglan dress (deep concavity & 180-deg asymmetry)
      H5_long_coat_giant_panels.json : Parametric Bezier tailored long trench coat (~2.6 m²/set, 1.45m panels)
      H6_wide_knit_1800_mega.json    : Real CAD tracksuit (54304 + Z80252) on wide W=1800 mm, 4,801 pcs, gcd=1
      H7_boutique_micro_order.json   : Real CAD 9968 graded XS..XL on W=1350 mm, micro boutique order (58 pcs)
      H8_cargo_straps_high_qty.json  : Real CAD 282626 + long thin straps (45:1) + qty=8 belt loops, >500x area ratio

  - 2 datasets (Cách 2 — 100% Pure Real-CAD Polygons from Original Datasets):
      H9_pure_54304_narrow_1220_3gap.json : Pure CAD 54304 on narrow W=1220 mm, 3 wide-gap sizes (XS/M/XXL), 3 pcs > W/2
      H10_pure_v3207_7sizes_bimodal.json  : Pure CAD V3207-BLUE graded across all 7 sizes XS..3XL, bimodal order, 93% W

Usage:
  .venv/bin/python scripts/generate_hard_dataset.py
"""

from __future__ import annotations

import json
import math
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from shapely.geometry import Polygon

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

SRC_DIR = REPO_ROOT / "data" / "dataset-FinalHackathon-main"
OUT_DIR = REPO_ROOT / "data" / "dataset-hard-realistic"

SIZE_T: dict[str, float] = {
    "XXS": -2.0,
    "XS": -1.0,
    "S": 0.0,
    "M": 1.0,
    "L": 2.0,
    "XL": 3.0,
    "XXL": 4.0,
    "3XL": 5.0,
}


# ==============================================================================
# Core Geometry & CAD Grading Utilities
# ==============================================================================

def _signed_area(pts: np.ndarray) -> float:
    x = pts[:, 0]
    y = pts[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def clean_polygon(pts: np.ndarray | list[list[float]], *, min_dup_tol: float = 0.05) -> list[list[float]]:
    """Normalize a 2D polygon to strict CCW, origin-shifted (min_x=0, min_y=0), simple valid JSON coords."""
    arr = np.asarray(pts, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] != 2 or len(arr) < 3:
        raise ValueError(f"Invalid polygon array shape: {arr.shape}")

    # Remove consecutive near-duplicate points
    dedup: list[np.ndarray] = [arr[0]]
    for pt in arr[1:]:
        if float(np.hypot(pt[0] - dedup[-1][0], pt[1] - dedup[-1][1])) >= min_dup_tol:
            dedup.append(pt)
    if len(dedup) >= 2 and float(np.hypot(dedup[0][0] - dedup[-1][0], dedup[0][1] - dedup[-1][1])) < min_dup_tol:
        dedup.pop()
    arr = np.asarray(dedup, dtype=np.float64)

    # Shift to origin
    arr[:, 0] -= float(np.min(arr[:, 0]))
    arr[:, 1] -= float(np.min(arr[:, 1]))

    # Enforce CCW winding (matching 100% of official datasets)
    if _signed_area(arr) < 0.0:
        arr = arr[::-1].copy()

    # Round cleanly to 3 decimals (matching official dataset precision)
    arr = np.round(arr, 3)
    # Re-zero tiny -0.0
    arr[np.abs(arr) < 1e-9] = 0.0
    # Re-shift exact min to 0.0 after rounding
    arr[:, 0] = np.round(arr[:, 0] - float(np.min(arr[:, 0])), 3)
    arr[:, 1] = np.round(arr[:, 1] - float(np.min(arr[:, 1])), 3)

    # Final dedup in case rounding merged adjacent vertices
    final: list[list[float]] = []
    for x, y in arr.tolist():
        if not final or math.hypot(x - final[-1][0], y - final[-1][1]) >= 1e-3:
            final.append([x, y])
    if len(final) >= 2 and math.hypot(final[0][0] - final[-1][0], final[0][1] - final[-1][1]) < 1e-3:
        final.pop()

    poly = Polygon(final)
    if not poly.is_valid or not poly.is_simple or poly.area <= 20.0 or not poly.exterior.is_ccw:
        raise ValueError(
            f"Cleaned polygon failed validity check: valid={poly.is_valid}, "
            f"simple={poly.is_simple}, area={poly.area:.2f}, ccw={poly.exterior.is_ccw}"
        )
    return final


def mirror_y_ccw(pts: list[list[float]]) -> list[list[float]]:
    """Create exact Y-axis mirror (-DX left/right pair) preserving grain along X and CCW winding."""
    arr = np.asarray(pts, dtype=np.float64)
    max_y = float(np.max(arr[:, 1]))
    mir = np.column_stack([arr[:, 0], max_y - arr[:, 1]])
    # Reflection reverses orientation; reversing order restores CCW
    mir = mir[::-1].copy()
    return clean_polygon(mir)


def cubic_bezier(p0: tuple[float, float], p1: tuple[float, float], p2: tuple[float, float], p3: tuple[float, float], n: int) -> list[tuple[float, float]]:
    """Sample cubic Bezier curve at n points including endpoints."""
    ts = np.linspace(0.0, 1.0, n)
    pts: list[tuple[float, float]] = []
    for t in ts:
        u = 1.0 - t
        x = (u**3) * p0[0] + 3 * (u**2) * t * p1[0] + 3 * u * (t**2) * p2[0] + (t**3) * p3[0]
        y = (u**3) * p0[1] + 3 * (u**2) * t * p1[1] + 3 * u * (t**2) * p2[1] + (t**3) * p3[1]
        pts.append((float(x), float(y)))
    return pts


def quad_bezier(p0: tuple[float, float], p1: tuple[float, float], p2: tuple[float, float], n: int) -> list[tuple[float, float]]:
    """Sample quadratic Bezier curve at n points including endpoints."""
    ts = np.linspace(0.0, 1.0, n)
    pts: list[tuple[float, float]] = []
    for t in ts:
        u = 1.0 - t
        x = (u**2) * p0[0] + 2 * u * t * p1[0] + (t**2) * p2[0]
        y = (u**2) * p0[1] + 2 * u * t * p1[1] + (t**2) * p2[1]
        pts.append((float(x), float(y)))
    return pts


def stitch_segments(segments: list[list[tuple[float, float]]]) -> list[list[float]]:
    """Chain ordered boundary curve segments into one closed CCW polygon."""
    pts: list[list[float]] = []
    for seg in segments:
        for x, y in seg:
            if not pts or math.hypot(x - pts[-1][0], y - pts[-1][1]) >= 0.2:
                pts.append([x, y])
    if len(pts) >= 2 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) < 0.2:
        pts.pop()
    return clean_polygon(pts)


def load_real_cad(filename: str) -> dict[str, Any]:
    return json.loads((SRC_DIR / filename).read_text(encoding="utf-8"))


def extrapolate_real_cad_pieces(
    raw: dict[str, Any],
    target_sizes: list[str],
    *,
    id_prefix: str = "",
    selected_ids: set[str] | None = None,
    xy_scale: tuple[float, float] = (1.0, 1.0),
) -> list[dict[str, Any]]:
    """Build piece catalog for `target_sizes` from a real S/M/L/XL CAD dataset.

    - Original sizes (`S`, `M`, `L`, `XL`) keep exact real CAD coordinates (optionally uniformly scaled if xy_scale != (1,1)).
    - Extrapolated sizes (`XS`, `XXL`, `3XL`) use per-vertex OLS linear grading across S/M/L/XL.
      If OLS extrapolation produces a tiny corner self-crossing on a complex notch, falls back cleanly
      to per-axis affine bbox grading from the nearest real size (`XL` or `S`) preserving exact shape & vertex count.
    """
    by_id: dict[str, dict[str, np.ndarray]] = {}
    qty_by_id: dict[str, int] = {}
    ordered_ids: list[str] = []

    for p in raw["pieces"]:
        pid = str(p["id"])
        if selected_ids is not None and pid not in selected_ids:
            continue
        if pid not in by_id:
            by_id[pid] = {}
            qty_by_id[pid] = int(p["quantity"])
            ordered_ids.append(pid)
        by_id[pid][str(p["size"])] = np.asarray(p["vertices"], dtype=np.float64)

    sx_global, sy_global = xy_scale
    base_sizes = ["S", "M", "L", "XL"]
    ts = np.array([0.0, 1.0, 2.0, 3.0], dtype=np.float64)
    t_mean = 1.5
    denom = float(np.sum((ts - t_mean) ** 2))  # 5.0

    out_pieces: list[dict[str, Any]] = []
    for sz in target_sizes:
        t_target = SIZE_T[sz]
        for pid in ordered_ids:
            mp = by_id[pid]
            if sz in mp:
                pts = mp[sz].copy()
            else:
                stack = np.stack([mp[s] for s in base_sizes], axis=0)
                b = np.tensordot(ts - t_mean, stack, axes=(0, 0)) / denom
                a = np.mean(stack, axis=0) - b * t_mean
                cand = a + b * t_target
                cand[:, 0] -= float(np.min(cand[:, 0]))
                cand[:, 1] -= float(np.min(cand[:, 1]))
                poly = Polygon(cand)
                if poly.is_valid and poly.is_simple and poly.area > 50.0 and poly.exterior.is_ccw:
                    pts = cand
                else:
                    # Fallback: affine bbox grading from nearest real size preserving exact vertex count
                    ref_sz = "XL" if t_target > 3.0 else "S"
                    steps = t_target - SIZE_T[ref_sz]
                    ref_pts = mp[ref_sz].copy()
                    dxs = [float(np.ptp(mp[s][:, 0])) for s in base_sizes]
                    dys = [float(np.ptp(mp[s][:, 1])) for s in base_sizes]
                    gx = float(np.median([dxs[i + 1] / max(dxs[i], 1.0) for i in range(3)]))
                    gy = float(np.median([dys[i + 1] / max(dys[i], 1.0) for i in range(3)]))
                    fx = gx ** steps
                    fy = gy ** steps
                    pts = np.column_stack([ref_pts[:, 0] * fx, ref_pts[:, 1] * fy])

            if sx_global != 1.0 or sy_global != 1.0:
                pts = np.column_stack([pts[:, 0] * sx_global, pts[:, 1] * sy_global])

            # Preserve exact original vertices when untouched, otherwise normalize cleanly
            if sz in mp and sx_global == 1.0 and sy_global == 1.0:
                verts = [[round(float(x), 3), round(float(y), 3)] for x, y in pts.tolist()]
            else:
                verts = clean_polygon(pts, min_dup_tol=0.01)

            out_pieces.append(
                {
                    "id": f"{id_prefix}{pid}",
                    "size": sz,
                    "quantity": qty_by_id[pid],
                    "vertices": verts,
                }
            )
    return out_pieces


# ==============================================================================
# Parametric Bezier CAD Garment Builders (H4 Flared Dress & H5 Long Trench Coat)
# ==============================================================================

def _build_h4_dress_size(sz: str) -> list[dict[str, Any]]:
    """Build an authentic flared A-line raglan midi dress (16 types, 18 pcs/set) with deep concavities & 180-deg taper."""
    t = SIZE_T[sz] - 1.0  # centered at M (t=0); XS=-2, S=-1, M=0, L=+1, XL=+2
    L = 1015.0 + 26.0 * t        # dress length (x-axis grain)
    w_hem = 455.0 + 26.0 * t     # wide flared hem
    w_waist = 188.0 + 13.0 * t   # narrow fitted waist
    w_bust = 252.0 + 15.0 * t    # bust width
    w_neck = 102.0 + 4.5 * t     # half-neck width
    x_waist = 355.0 + 9.0 * t
    x_arm = 215.0 + 7.0 * t

    pieces: list[dict[str, Any]] = []

    def add_pair(pid: str, pts: list[list[float]], qty: int = 1) -> None:
        pieces.append({"id": pid, "size": sz, "quantity": qty, "vertices": pts})
        pieces.append({"id": f"{pid}-DX", "size": sz, "quantity": qty, "vertices": mirror_y_ccw(pts)})

    def add_one(pid: str, pts: list[list[float]], qty: int = 1) -> None:
        pieces.append({"id": pid, "size": sz, "quantity": qty, "vertices": pts})

    # 1. BODICE_FR (& -DX): Flared A-line princess front with deep concave scoop neck, deep raglan armhole, pinched waist, sweeping hem
    # Bottom edge: center front princess curve -> flared hem -> side seam waist inward curve -> concave raglan armhole -> deep scoop neckline
    bod_fr = stitch_segments([
        # Center-front seam (slight princess curve from neckline dip x=105 to hem x=L)
        cubic_bezier((108.0, 28.0), (260.0, 62.0), (560.0, 48.0), (L, 0.0), 14),
        # Flared curved hem (x=L sweeping slightly back at side seam)
        cubic_bezier((L, 0.0), (L + 18.0, w_hem * 0.38), (L - 5.0, w_hem * 0.74), (L - 36.0, w_hem), 12),
        # Side seam: dramatic A-line taper from wide hem (w_hem) to pinched waist (w_waist) to bust (w_bust)
        cubic_bezier((L - 36.0, w_hem), (x_waist + 190.0, w_waist * 1.10), (x_waist + 45.0, w_waist * 0.88), (x_waist, w_waist), 12),
        cubic_bezier((x_waist, w_waist), (x_waist - 55.0, w_waist * 1.04), (x_arm + 45.0, w_bust * 0.96), (x_arm, w_bust), 8),
        # Deep concave raglan armhole curve sweeping up to shoulder tip
        cubic_bezier((x_arm, w_bust), (x_arm - 65.0, w_bust * 0.56), (95.0, w_neck + 58.0), (0.0, w_neck + 26.0), 12),
        # Deep concave scoop front neckline back to center front
        cubic_bezier((0.0, w_neck + 26.0), (26.0, w_neck * 0.70), (62.0, 32.0), (108.0, 28.0), 10),
    ])
    add_pair("BODICE_FR", bod_fr)

    # 2. BODICE_BK (& -DX): Flared back panel with deep V-back cutout & raglan armhole
    bod_bk = stitch_segments([
        cubic_bezier((142.0, 18.0), (310.0, 46.0), (620.0, 34.0), (L - 10.0, 0.0), 12),
        cubic_bezier((L - 10.0, 0.0), (L + 10.0, w_hem * 0.36), (L - 10.0, w_hem * 0.72), (L - 42.0, w_hem * 0.94), 12),
        cubic_bezier((L - 42.0, w_hem * 0.94), (x_waist + 180.0, w_waist * 1.06), (x_waist + 35.0, w_waist * 0.84), (x_waist, w_waist * 0.96), 12),
        cubic_bezier((x_waist, w_waist * 0.96), (x_waist - 50.0, w_waist * 1.02), (x_arm + 40.0, w_bust * 0.92), (x_arm - 10.0, w_bust * 0.96), 8),
        cubic_bezier((x_arm - 10.0, w_bust * 0.96), (x_arm - 78.0, w_bust * 0.50), (88.0, w_neck + 42.0), (0.0, w_neck + 16.0), 12),
        # Deep concave V-back neckline
        cubic_bezier((0.0, w_neck + 16.0), (48.0, w_neck * 0.56), (95.0, 24.0), (142.0, 18.0), 10),
    ])
    add_pair("BODICE_BK", bod_bk)

    # 3. SIDE_GORE (& -DX): Strongly tapered curved godet/gore panel (head-to-toe 180-deg interlock star!)
    g_len = 670.0 + 18.0 * t
    g_w_hi = 258.0 + 14.0 * t
    g_w_lo = 58.0 + 4.0 * t
    gore = stitch_segments([
        cubic_bezier((0.0, 24.0), (g_len * 0.36, 48.0), (g_len * 0.72, 16.0), (g_len, 0.0), 10),
        cubic_bezier((g_len, 0.0), (g_len + 14.0, g_w_hi * 0.48), (g_len + 4.0, g_w_hi * 0.82), (g_len - 18.0, g_w_hi), 10),
        cubic_bezier((g_len - 18.0, g_w_hi), (g_len * 0.65, g_w_hi * 0.55), (g_len * 0.30, g_w_lo * 1.35), (0.0, 24.0 + g_w_lo), 12),
        [(0.0, 24.0 + g_w_lo), (0.0, 24.0)],
    ])
    add_pair("SIDE_GORE", gore)

    # 4. RAGLAN_SLV (& -DX): Curved raglan bell sleeve (concave armhole cap + pinched elbow + flared cuff)
    slv_l = 565.0 + 16.0 * t
    slv_cap = 265.0 + 14.0 * t
    slv_cuff = 335.0 + 16.0 * t
    slv_mid = 165.0 + 9.0 * t
    slv = stitch_segments([
        # Underarm curve (pinched elbow -> flared bell cuff)
        cubic_bezier((118.0, 38.0), (265.0, 88.0), (420.0, 52.0), (slv_l, 0.0), 12),
        # Flared bell cuff hem
        cubic_bezier((slv_l, 0.0), (slv_l + 20.0, slv_cuff * 0.45), (slv_l + 8.0, slv_cuff * 0.80), (slv_l - 12.0, slv_cuff), 10),
        # Outer seam back to raglan shoulder
        cubic_bezier((slv_l - 12.0, slv_cuff), (410.0, slv_mid + 55.0), (255.0, slv_mid + 48.0), (105.0, slv_cap), 12),
        # Concave raglan sleeve cap with shoulder dart dip
        cubic_bezier((105.0, slv_cap), (58.0, slv_cap * 0.72), (24.0, slv_cap * 0.60), (0.0, slv_cap * 0.46), 8),
        cubic_bezier((0.0, slv_cap * 0.46), (38.0, slv_cap * 0.30), (74.0, 68.0), (118.0, 38.0), 8),
    ])
    add_pair("RAGLAN_SLV", slv)

    # 5. YOKE_C: Deep C-shaped concave shoulder/collar yoke (solidity ~ 0.48 — true pocket for tucking small parts!)
    yk_r_out = 235.0 + 12.0 * t
    yk_r_in = 148.0 + 8.0 * t
    thetas = np.linspace(-0.43 * math.pi, 0.43 * math.pi, 18)
    outer_arc = [(yk_r_out * math.cos(a) * 0.88, yk_r_out * math.sin(a)) for a in thetas]
    inner_arc = [(yk_r_in * math.cos(a) * 0.88, yk_r_in * math.sin(a)) for a in reversed(thetas)]
    yoke_c = stitch_segments([outer_arc, inner_arc])
    add_one("YOKE_C", yoke_c)

    # 6. COLLAR_ARCH: Curved Peter-Pan crescent collar (solidity ~ 0.56)
    cr_out = 210.0 + 10.0 * t
    cr_in = 142.0 + 7.0 * t
    cth = np.linspace(-0.38 * math.pi, 0.38 * math.pi, 16)
    c_out = [(cr_out * math.cos(a) * 0.78, cr_out * math.sin(a)) for a in cth]
    c_in = [(cr_in * math.cos(a) * 0.78, cr_in * math.sin(a)) for a in reversed(cth)]
    add_one("COLLAR_ARCH", stitch_segments([c_out, c_in]))

    # 7. FACING_NECK_F & FACING_NECK_B: U-shaped concave neck facings
    for fid, r1, r2, span in [
        ("FACING_NECK_F", 162.0 + 8.0 * t, 108.0 + 5.0 * t, 0.45 * math.pi),
        ("FACING_NECK_B", 150.0 + 7.5 * t, 102.0 + 5.0 * t, 0.42 * math.pi),
    ]:
        fth = np.linspace(-span, span, 14)
        fo = [(r1 * math.cos(a) * 0.82, r1 * math.sin(a)) for a in fth]
        fi = [(r2 * math.cos(a) * 0.82, r2 * math.sin(a)) for a in reversed(fth)]
        add_one(fid, stitch_segments([fo, fi]))

    # 8. CUFF_CURV (& -DX): Curved flared sleeve cuffs
    cf_l = 290.0 + 14.0 * t
    cf_h = 74.0 + 3.0 * t
    cuff = stitch_segments([
        quad_bezier((0.0, 26.0), (cf_l * 0.5, 0.0), (cf_l, 26.0), 10),
        [(cf_l, 26.0), (cf_l - 14.0, 26.0 + cf_h)],
        quad_bezier((cf_l - 14.0, 26.0 + cf_h), (cf_l * 0.5, cf_h - 4.0), (14.0, 26.0 + cf_h), 10),
        [(14.0, 26.0 + cf_h), (0.0, 26.0)],
    ])
    add_pair("CUFF_CURV", cuff)

    # 9. PKT_INSEAM (qty=2): Teardrop inseam pocket bags (size-graded slightly, fit inside concave pockets!)
    pk_l = 225.0 + 7.0 * t
    pk_w = 135.0 + 4.5 * t
    pkt = stitch_segments([
        [(0.0, 25.0), (110.0, 0.0)],
        cubic_bezier((110.0, 0.0), (pk_l * 0.86, 0.0), (pk_l, pk_w * 0.25), (pk_l, pk_w * 0.55), 8),
        cubic_bezier((pk_l, pk_w * 0.55), (pk_l, pk_w * 0.92), (pk_l * 0.52, pk_w), (28.0, pk_w * 0.85), 8),
        [(28.0, pk_w * 0.85), (0.0, 25.0)],
    ])
    add_one("PKT_INSEAM", pkt, qty=2)

    # 10. WAIST_TIE (qty=2): Tapered waist tie sash
    wt_l = 840.0 + 28.0 * t
    wt_w = 72.0 + 3.0 * t
    tie = stitch_segments([
        [(0.0, 12.0), (wt_l - 85.0, 0.0), (wt_l, wt_w * 0.35), (wt_l - 55.0, wt_w), (0.0, wt_w - 12.0)],
    ])
    add_one("WAIST_TIE", tie, qty=2)

    return pieces


def _build_h5_coat_size(sz: str) -> list[dict[str, Any]]:
    """Build a tailored long trench / overcoat (15 types, 17 pcs/set, ~2.6 m²/set, panels up to 1.48m)."""
    t = SIZE_T[sz] - 1.5  # centered between M and L; S=-1.5, M=-0.5, L=+0.5, XL=+1.5, XXL=+2.5
    L = 1365.0 + 32.0 * t      # giant panel length ~ 1317 .. 1445 mm
    w_fr = 385.0 + 22.0 * t    # front coat panel width ~ 352 .. 440 mm
    w_bk = 345.0 + 20.0 * t    # back panel width ~ 315 .. 395 mm
    x_arm = 270.0 + 8.0 * t
    x_waist = 475.0 + 10.0 * t

    pieces: list[dict[str, Any]] = []

    def add_pair(pid: str, pts: list[list[float]], qty: int = 1) -> None:
        pieces.append({"id": pid, "size": sz, "quantity": qty, "vertices": pts})
        pieces.append({"id": f"{pid}-DX", "size": sz, "quantity": qty, "vertices": mirror_y_ccw(pts)})

    def add_one(pid: str, pts: list[list[float]], qty: int = 1) -> None:
        pieces.append({"id": pid, "size": sz, "quantity": qty, "vertices": pts})

    # 1. COAT_FR (& -DX): Long double-breasted front panel with notched lapel & curved armhole
    coat_fr = stitch_segments([
        # Front straight double-breasted placket edge -> curved hem
        [(95.0, 0.0), (L, 0.0)],
        quad_bezier((L, 0.0), (L + 10.0, w_fr * 0.52), (L - 18.0, w_fr), 10),
        # Side seam with subtle waist suppression
        cubic_bezier((L - 18.0, w_fr), (x_waist + 260.0, w_fr * 0.90), (x_waist + 45.0, w_fr * 0.78), (x_waist, w_fr * 0.82), 12),
        cubic_bezier((x_waist, w_fr * 0.82), (x_arm + 60.0, w_fr * 0.88), (x_arm + 20.0, w_fr * 0.92), (x_arm, w_fr * 0.93), 8),
        # Deep curved coat armhole
        cubic_bezier((x_arm, w_fr * 0.93), (x_arm - 65.0, w_fr * 0.62), (110.0, w_fr * 0.68), (22.0, w_fr * 0.74), 12),
        # Shoulder slope
        [(22.0, w_fr * 0.74), (0.0, w_fr * 0.34)],
        # Concave notched lapel gorge & collar break
        cubic_bezier((0.0, w_fr * 0.34), (48.0, w_fr * 0.32), (76.0, w_fr * 0.16), (95.0, 0.0), 8),
    ])
    add_pair("COAT_FR", coat_fr)

    # 2. COAT_BK (& -DX): Long back panel with back vent step & armhole curve
    coat_bk = stitch_segments([
        # Center back seam with lower vent projection
        [(48.0, 26.0), (L - 380.0, 26.0), (L - 365.0, 0.0), (L, 0.0)],
        quad_bezier((L, 0.0), (L + 8.0, w_bk * 0.52), (L - 16.0, w_bk), 10),
        cubic_bezier((L - 16.0, w_bk), (x_waist + 250.0, w_bk * 0.88), (x_waist + 35.0, w_bk * 0.76), (x_waist, w_bk * 0.80), 12),
        cubic_bezier((x_waist, w_bk * 0.80), (x_arm + 55.0, w_bk * 0.87), (x_arm + 15.0, w_bk * 0.91), (x_arm, w_bk * 0.92), 8),
        cubic_bezier((x_arm, w_bk * 0.92), (x_arm - 70.0, w_bk * 0.66), (95.0, w_bk * 0.72), (18.0, w_bk * 0.76), 12),
        [(18.0, w_bk * 0.76), (0.0, w_bk * 0.30)],
        quad_bezier((0.0, w_bk * 0.30), (20.0, 38.0), (48.0, 26.0), 8),
    ])
    add_pair("COAT_BK", coat_bk)

    # 3. SLV_TOP (& -DX): Two-piece tailored coat upper sleeve (high bell sleeve head + elbow curve)
    slv_l = 675.0 + 18.0 * t
    slv_w = 278.0 + 15.0 * t
    slv_top = stitch_segments([
        cubic_bezier((155.0, 24.0), (340.0, 0.0), (520.0, 12.0), (slv_l, 32.0), 10),
        [(slv_l, 32.0), (slv_l - 12.0, slv_w * 0.76)],
        cubic_bezier((slv_l - 12.0, slv_w * 0.76), (510.0, slv_w * 0.92), (330.0, slv_w * 1.00), (145.0, slv_w * 0.94), 10),
        # Tailored bell-shaped sleeve head
        cubic_bezier((145.0, slv_w * 0.94), (65.0, slv_w * 0.96), (0.0, slv_w * 0.72), (0.0, slv_w * 0.48), 10),
        cubic_bezier((0.0, slv_w * 0.48), (0.0, slv_w * 0.22), (75.0, 30.0), (155.0, 24.0), 10),
    ])
    add_pair("SLV_TOP", slv_top)

    # 4. SLV_UND (& -DX): Curved under-sleeve
    us_l = 555.0 + 15.0 * t
    us_w = 152.0 + 8.0 * t
    slv_und = stitch_segments([
        cubic_bezier((0.0, 24.0), (us_l * 0.42, 0.0), (us_l * 0.76, 8.0), (us_l, 22.0), 10),
        [(us_l, 22.0), (us_l - 10.0, us_w * 0.86)],
        cubic_bezier((us_l - 10.0, us_w * 0.86), (us_l * 0.65, us_w), (us_l * 0.30, us_w * 0.92), (0.0, us_w * 0.88), 10),
        quad_bezier((0.0, us_w * 0.88), (28.0, us_w * 0.52), (0.0, 24.0), 8),
    ])
    add_pair("SLV_UND", slv_und)

    # 5. FACING_FR (& -DX): Long curved front lapel facing (~1.33m long!)
    fc_l = L - 40.0
    fc_w = 148.0 + 7.0 * t
    facing = stitch_segments([
        [(48.0, 0.0), (fc_l, 0.0), (fc_l, fc_w * 0.72)],
        cubic_bezier((fc_l, fc_w * 0.72), (fc_l * 0.62, fc_w * 0.78), (320.0, fc_w * 0.96), (0.0, fc_w), 12),
        quad_bezier((0.0, fc_w), (24.0, fc_w * 0.45), (48.0, 0.0), 8),
    ])
    add_pair("FACING_FR", facing)

    # 6. COLLAR_TOP & COLLAR_STAND
    col_l = 445.0 + 18.0 * t
    col_h = 112.0 + 4.5 * t
    collar = stitch_segments([
        quad_bezier((0.0, 22.0), (col_l * 0.5, 0.0), (col_l, 22.0), 10),
        [(col_l, 22.0), (col_l + 24.0, col_h)],
        quad_bezier((col_l + 24.0, col_h), (col_l * 0.5, col_h - 14.0), (-24.0, col_h), 10),
        [(-24.0, col_h), (0.0, 22.0)],
    ])
    add_one("COLLAR_TOP", collar)

    st_l = 430.0 + 17.0 * t
    st_h = 54.0 + 2.0 * t
    stand = stitch_segments([
        quad_bezier((0.0, 18.0), (st_l * 0.5, 0.0), (st_l, 18.0), 10),
        [(st_l, 18.0), (st_l - 8.0, 18.0 + st_h)],
        quad_bezier((st_l - 8.0, 18.0 + st_h), (st_l * 0.5, st_h), (8.0, 18.0 + st_h), 10),
        [(8.0, 18.0 + st_h), (0.0, 18.0)],
    ])
    add_one("COLLAR_STAND", stand)

    # 7. STORM_SHIELD: Asymmetric trench gun flap
    ss_l = 320.0 + 12.0 * t
    ss_w = 215.0 + 10.0 * t
    shield = stitch_segments([
        [(0.0, 0.0), (ss_l, 0.0)],
        cubic_bezier((ss_l, 0.0), (ss_l * 0.92, ss_w * 0.58), (ss_l * 0.58, ss_w * 0.96), (25.0, ss_w), 12),
        quad_bezier((25.0, ss_w), (62.0, ss_w * 0.52), (0.0, 0.0), 8),
    ])
    add_one("STORM_SHIELD", shield)

    # 8. BELT_LONG: Giant coat tie belt (~1.48m long!)
    bt_l = 1435.0 + 36.0 * t
    bt_w = 96.0 + 3.0 * t
    belt = stitch_segments([
        [(0.0, 0.0), (bt_l - 38.0, 0.0), (bt_l, bt_w * 0.5), (bt_l - 38.0, bt_w), (0.0, bt_w)],
    ])
    add_one("BELT_LONG", belt)

    # 9. PKT_WELT (qty=2) & TAB_CUFF (qty=2)
    pw_l = 218.0 + 6.0 * t
    pw_w = 192.0 + 5.0 * t
    pkt = stitch_segments([
        [(0.0, 0.0), (pw_l, 0.0), (pw_l, pw_w * 0.72)],
        quad_bezier((pw_l, pw_w * 0.72), (pw_l * 0.5, pw_w * 1.05), (0.0, pw_w * 0.72), 10),
        [(0.0, pw_w * 0.72), (0.0, 0.0)],
    ])
    add_one("PKT_WELT", pkt, qty=2)

    tb_l = 162.0 + 4.0 * t
    tb_w = 48.0 + 1.5 * t
    tab = stitch_segments([
        [(0.0, 0.0), (tb_l - 18.0, 0.0), (tb_l, tb_w * 0.5), (tb_l - 18.0, tb_w), (0.0, tb_w)],
    ])
    add_one("TAB_CUFF", tab, qty=2)

    return pieces


# ==============================================================================
# Builders for All 10 Hard-Realistic Datasets (8 Cách 1 + 2 Cách 2)
# ==============================================================================

def build_all_datasets() -> list[tuple[str, str, str, dict[str, Any]]]:
    """Return list of (filename, group, summary_note, dataset_dict)."""
    datasets: list[tuple[str, str, str, dict[str, Any]]] = []

    # ------------------------------------------------------------------
    # H1 (Cách 1 — Real CAD): Narrow 45" denim W=1150mm, 5 sizes XS..XL, gcd=1
    # Based on 44720.json (WBIN hits 97.8% W at XL, WBR > 50% W, huge Y-width bottleneck)
    # ------------------------------------------------------------------
    raw_44720 = load_real_cad("44720.json")
    h1_sizes = ["XS", "S", "M", "L", "XL"]
    datasets.append((
        "H1_narrow_denim_1150.json",
        "way1_hybrid",
        "Real CAD 44720 on narrow 45\" fabric (W=1150mm), 5 sizes XS..XL, gcd=1; severe Y-width bottleneck (max_dy=97.8% W)",
        {
            "W": 1150,
            "order": {"XS": 47, "S": 139, "M": 211, "L": 173, "XL": 89},
            "pieces": extrapolate_real_cad_pieces(raw_44720, h1_sizes),
        },
    ))

    # ------------------------------------------------------------------
    # H2 (Cách 1 — Real CAD): 6 sizes XS..XXL (D>4), extreme 28.8x skew, gcd=1
    # Based on 228.json (WB up to 1183mm = 80% W at XXL, strong 3-mode orientation spread)
    # ------------------------------------------------------------------
    raw_228 = load_real_cad("228.json")
    h2_sizes = ["XS", "S", "M", "L", "XL", "XXL"]
    datasets.append((
        "H2_sixsize_skew_coprime.json",
        "way1_hybrid",
        "Real CAD 228 graded to 6 sizes XS..XXL (D>4), extreme 28.8x tail skew (11..317), gcd=1",
        {
            "W": 1480,
            "order": {"XS": 13, "S": 89, "M": 317, "L": 263, "XL": 79, "XXL": 11},
            "pieces": extrapolate_real_cad_pieces(raw_228, h2_sizes),
        },
    ))

    # ------------------------------------------------------------------
    # H3 (Cách 1 — Real CAD engineered): 32-type/34-pc tailored jacket, 6 active + 3XL=0, >256 NFP types
    # Combines all 23 pieces of IN51.json + 9 real jacket trim/lining/yoke pieces from 54304.json
    # ------------------------------------------------------------------
    raw_in51 = load_real_cad("IN51.json")
    raw_54304 = load_real_cad("54304.json")
    h3_sizes = ["XS", "S", "M", "L", "XL", "XXL", "3XL"]
    extra_54304_ids = {
        "BKYK1", "FRYK", "FRYK-DX", "BAGDAP", "BAGDAP-DX",
        "CUFF", "CUFF-DX", "CL", "CLST",
    }
    # Verify which IDs actually exist in 54304 and pick 9 realistic distinct trim/yoke/cuff pieces
    avail_54304 = sorted({p["id"] for p in raw_54304["pieces"] if p["size"] == "M"})
    # Prefer -DX pairs + structured top trims (9 types total)
    picked_54304: list[str] = []
    for cand in ["BKYK1", "SLVMID", "SLVMID-DX", "BAGDAP", "BAGDAP-DX", "FR", "FR-DX"]:
        if cand in avail_54304 and cand not in picked_54304:
            picked_54304.append(cand)
    for cand in avail_54304:
        if len(picked_54304) >= 9:
            break
        if cand not in picked_54304:
            picked_54304.append(cand)
    h3_pcs = extrapolate_real_cad_pieces(raw_in51, h3_sizes) + extrapolate_real_cad_pieces(
        raw_54304, h3_sizes, id_prefix="LIN_", selected_ids=set(picked_54304), xy_scale=(0.82, 0.82)
    )
    # Sort pieces by size order for clean file structure
    h3_pcs.sort(key=lambda p: (h3_sizes.index(p["size"]), p["id"]))
    datasets.append((
        "H3_jacket_32pcs_6sizes.json",
        "way1_hybrid",
        "Engineered 32-type/34-pc tailored jacket (IN51 + 54304 trims), 6 active sizes + 3XL=0 spec guard; 384 item types in set_one_way (>256 NFP cap)",
        {
            "W": 1520,
            "order": {"XS": 41, "S": 103, "M": 167, "L": 151, "XL": 83, "XXL": 29, "3XL": 0},
            "pieces": h3_pcs,
        },
    ))

    # ------------------------------------------------------------------
    # H4 (Cách 1 — Parametric Bezier CAD): Flared A-line raglan dress, deep concavity & 180° asymmetry
    # ------------------------------------------------------------------
    h4_sizes = ["XS", "S", "M", "L", "XL"]
    h4_pcs: list[dict[str, Any]] = []
    for sz in h4_sizes:
        h4_pcs.extend(_build_h4_dress_size(sz))
    datasets.append((
        "H4_flared_concave_dress.json",
        "way1_hybrid",
        "Parametric Bezier CAD flared A-line raglan dress (deep armholes, C-yoke, curved gores, -DX pairs); low solidity & strong 180-deg asymmetry",
        {
            "W": 1400,
            "order": {"XS": 53, "S": 127, "M": 199, "L": 143, "XL": 61},
            "pieces": h4_pcs,
        },
    ))

    # ------------------------------------------------------------------
    # H5 (Cách 1 — Parametric Bezier CAD): Tailored long trench coat (~2.6 m²/set, 1.45m panels)
    # ------------------------------------------------------------------
    h5_sizes = ["S", "M", "L", "XL", "XXL"]
    h5_pcs: list[dict[str, Any]] = []
    for sz in h5_sizes:
        h5_pcs.extend(_build_h5_coat_size(sz))
    datasets.append((
        "H5_long_coat_giant_panels.json",
        "way1_hybrid",
        "Parametric Bezier CAD tailored trench coat (~2.6 m²/set, 1.45m panels & belt); extreme end-loss & short-table capacity pressure",
        {
            "W": 1500,
            "order": {"S": 37, "M": 73, "L": 89, "XL": 53, "XXL": 23},
            "pieces": h5_pcs,
        },
    ))

    # ------------------------------------------------------------------
    # H6 (Cách 1 — Real CAD): Wide 72" knit W=1800mm, mega export order 4,801 pcs, gcd=1
    # Full athletic tracksuit set: 12 real top pieces (54304) + 12 real bottom pieces (Z80252) = 24 types, 26 pcs/set
    # ------------------------------------------------------------------
    raw_z80252 = load_real_cad("Z80252.json")
    h6_sizes = ["S", "M", "L", "XL", "XXL"]
    # Pick top 12 largest piece types from 54304 and top 12 from Z80252 (keeping -DX partners together!)
    def _pick_paired_top(raw_d: dict[str, Any], target_n: int) -> set[str]:
        m_pcs = [p for p in raw_d["pieces"] if p["size"] == "M"]
        m_pcs.sort(key=lambda p: -Polygon(p["vertices"]).area * int(p["quantity"]))
        all_ids = {p["id"] for p in m_pcs}
        chosen: list[str] = []
        for p in m_pcs:
            pid = p["id"]
            if pid in chosen:
                continue
            partner = pid[:-3] if pid.endswith("-DX") else f"{pid}-DX"
            if partner in all_ids:
                if len(chosen) + 2 <= target_n:
                    chosen.extend([pid, partner])
            else:
                if len(chosen) + 1 <= target_n:
                    chosen.append(pid)
            if len(chosen) >= target_n:
                break
        return set(chosen)

    top_54304_ids = _pick_paired_top(raw_54304, 12)
    bot_z80252_ids = _pick_paired_top(raw_z80252, 12)
    h6_pcs = extrapolate_real_cad_pieces(
        raw_54304, h6_sizes, id_prefix="TOP_", selected_ids=top_54304_ids
    ) + extrapolate_real_cad_pieces(
        raw_z80252, h6_sizes, id_prefix="BOT_", selected_ids=bot_z80252_ids
    )
    h6_pcs.sort(key=lambda p: (h6_sizes.index(p["size"]), p["id"]))
    datasets.append((
        "H6_wide_knit_1800_mega.json",
        "way1_hybrid",
        "Real CAD tracksuit set (54304 top + Z80252 bottom, 24 types) on wide 72\" knit W=1800mm; mega export order 4,801 pcs, gcd=1",
        {
            "W": 1800,
            "order": {"S": 713, "M": 1247, "L": 1381, "XL": 963, "XXL": 497},
            "pieces": h6_pcs,
        },
    ))

    # ------------------------------------------------------------------
    # H7 (Cách 1 — Real CAD): Micro boutique order (58 pcs total, 5..19/size), hard asymmetric 9968 on W=1350mm
    # ------------------------------------------------------------------
    raw_9968 = load_real_cad("9968.json")
    h7_sizes = ["XS", "S", "M", "L", "XL"]
    datasets.append((
        "H7_boutique_micro_order.json",
        "way1_hybrid",
        "Real CAD 9968 (asymmetric curved jeans) graded XS..XL on W=1350mm; micro boutique order 58 pcs (5..19/size, gcd=1)",
        {
            "W": 1350,
            "order": {"XS": 5, "S": 13, "M": 19, "L": 14, "XL": 7},
            "pieces": extrapolate_real_cad_pieces(raw_9968, h7_sizes),
        },
    ))

    # ------------------------------------------------------------------
    # H8 (Cách 1 — Real CAD + industrial straps/high-qty): 282626 trousers + 1.48m thin straps + qty=8 belt loops
    # Extreme max/min area ratio (>500x), aspect ratio 45:1, strong skew 12.6x, gcd=1
    # ------------------------------------------------------------------
    raw_282626 = load_real_cad("282626.json")
    h8_sizes = ["S", "M", "L", "XL"]
    h8_pcs = extrapolate_real_cad_pieces(raw_282626, h8_sizes)
    for sz in h8_sizes:
        t = SIZE_T[sz]  # 0..3
        # Long thin tapered suspender/piping strap (~1380..1515 mm x 32 mm, qty=2)
        st_l = 1380.0 + 45.0 * t
        st_w = 32.0
        strap = clean_polygon([[0.0, 0.0], [st_l - 16.0, 0.0], [st_l, st_w * 0.5], [st_l - 16.0, st_w], [0.0, st_w]])
        # High-multiplicity small belt-loop / cargo tab (42 x 24 mm, qty=8 -> area ~ 1008 mm² vs BKTR ~ 320,000 mm² => >300-500x!)
        tab = clean_polygon([[0.0, 0.0], [34.0, 0.0], [42.0, 12.0], [34.0, 24.0], [0.0, 24.0]])
        # Curved cargo bellows flap (left/right -DX pair)
        fl_l = 185.0 + 7.0 * t
        fl_w = 88.0 + 3.5 * t
        flap = stitch_segments([
            [(0.0, 0.0), (fl_l, 0.0), (fl_l, fl_w * 0.65)],
            quad_bezier((fl_l, fl_w * 0.65), (fl_l * 0.55, fl_w * 1.05), (0.0, fl_w * 0.78), 8),
            [(0.0, fl_w * 0.78), (0.0, 0.0)],
        ])
        h8_pcs.extend([
            {"id": "STRAP_LONG", "size": sz, "quantity": 2, "vertices": strap},
            {"id": "LOOP_MICRO", "size": sz, "quantity": 8, "vertices": tab},
            {"id": "CARGO_FLAP", "size": sz, "quantity": 1, "vertices": flap},
            {"id": "CARGO_FLAP-DX", "size": sz, "quantity": 1, "vertices": mirror_y_ccw(flap)},
        ])
    h8_pcs.sort(key=lambda p: (h8_sizes.index(p["size"]), p["id"]))
    datasets.append((
        "H8_cargo_straps_high_qty.json",
        "way1_hybrid",
        "Real CAD 282626 trousers + 1.48m ultra-thin straps (45:1) + qty=8 micro tabs + cargo flaps; >350-500x area ratio, 12.6x skew, gcd=1",
        {
            "W": 1420,
            "order": {"S": 31, "M": 289, "L": 277, "XL": 23},
            "pieces": h8_pcs,
        },
    ))

    # ------------------------------------------------------------------
    # H9 (Cách 2 — 100% Pure Real-CAD): 54304.json on narrow W=1220mm, 3 wide-gap sizes (XS / M / XXL), gcd=1
    # THREE pieces/set exceed W/2 (BKYK1=69% W, HEMBK=60% W, BK=58% W at XXL) while XS pieces fit beside them!
    # ------------------------------------------------------------------
    h9_sizes = ["XS", "M", "XXL"]
    datasets.append((
        "H9_pure_54304_narrow_1220_3gap.json",
        "way2_pure_cad",
        "100% Pure Real-CAD 54304 on narrow W=1220mm, 3 wide-gap sizes (XS/M/XXL), gcd=1; 3 panels/set > W/2 creating massive cross-size Y-interlock",
        {
            "W": 1220,
            "order": {"XS": 149, "M": 311, "XXL": 97},
            "pieces": extrapolate_real_cad_pieces(raw_54304, h9_sizes),
        },
    ))

    # ------------------------------------------------------------------
    # H10 (Cách 2 — 100% Pure Real-CAD): V3207-BLUE.json graded across ALL 7 active sizes XS..3XL, bimodal order, gcd=1
    # Hardest original concave/asymmetric geometry (w_sol=0.877, min_iou180=0.19), max_dy=93.2% W at 3XL, 252 NFP types!
    # ------------------------------------------------------------------
    raw_v3207 = load_real_cad("V3207-BLUE.json")
    h10_sizes = ["XS", "S", "M", "L", "XL", "XXL", "3XL"]
    datasets.append((
        "H10_pure_v3207_7sizes_bimodal.json",
        "way2_pure_cad",
        "100% Pure Real-CAD V3207-BLUE (hardest concave/asymmetric original) graded across all 7 sizes XS..3XL, bimodal order, gcd=1, max_dy=93.2% W",
        {
            "W": 1460,
            "order": {"XS": 137, "S": 193, "M": 41, "L": 37, "XL": 229, "XXL": 163, "3XL": 53},
            "pieces": extrapolate_real_cad_pieces(raw_v3207, h10_sizes),
        },
    ))

    return datasets


# ==============================================================================
# Strict Audit & Comparative Distribution Telemetry
# ==============================================================================

def audit_dataset(name: str, group: str, d: dict[str, Any]) -> dict[str, Any]:
    W = float(d["W"])
    order_all = d["order"]
    active_order = {s: int(q) for s, q in order_all.items() if int(q) > 0}
    zero_sizes = [s for s, q in order_all.items() if int(q) == 0]
    pieces = d["pieces"]
    assert W > 0, f"{name}: invalid W"
    assert active_order, f"{name}: empty active order"

    by_sz: dict[str, list[dict[str, Any]]] = {}
    for p in pieces:
        sz = str(p["size"])
        pts = p["vertices"]
        poly = Polygon(pts)
        assert poly.is_valid and poly.is_simple, f"{name}: invalid polygon {sz}/{p['id']}"
        assert poly.exterior.is_ccw, f"{name}: non-CCW polygon {sz}/{p['id']}"
        assert poly.area > 20.0, f"{name}: tiny area {sz}/{p['id']} ({poly.area})"
        minx, miny, maxx, maxy = poly.bounds
        assert abs(minx) <= 0.01 and abs(miny) <= 0.01, f"{name}: not origin-shifted {sz}/{p['id']} ({minx},{miny})"
        assert maxy <= W - 15.0, f"{name}: piece {sz}/{p['id']} dy={maxy:.1f} too close to/exceeds W={W}"
        by_sz.setdefault(sz, []).append(p)

    # Check identical piece structure & vertex counts across all sizes present
    all_szs = list(order_all.keys())
    ref_struct = sorted((p["id"], int(p["quantity"]), len(p["vertices"])) for p in by_sz[all_szs[0]])
    for sz in all_szs[1:]:
        cur_struct = sorted((p["id"], int(p["quantity"]), len(p["vertices"])) for p in by_sz[sz])
        assert cur_struct == ref_struct, f"{name}: size {sz} structure mismatch vs {all_szs[0]}"

    # Check strictly increasing area across ordered sizes
    sz_areas = {
        sz: sum(Polygon(p["vertices"]).area * int(p["quantity"]) for p in by_sz[sz])
        for sz in all_szs
    }
    ordered_szs = sorted(all_szs, key=lambda s: SIZE_T[s])
    for i in range(len(ordered_szs) - 1):
        a0, a1 = sz_areas[ordered_szs[i]], sz_areas[ordered_szs[i + 1]]
        assert a1 > a0, f"{name}: non-monotonic area {ordered_szs[i]}({a0:.0f}) -> {ordered_szs[i+1]}({a1:.0f})"

    # Compute rich geometry metrics on largest active size (worst-case width) & median active size
    active_ordered = sorted(active_order.keys(), key=lambda s: SIZE_T[s])
    rep_sz = active_ordered[len(active_ordered) // 2]
    max_sz = active_ordered[-1]

    areas, dxs, dys, sols, iou180s = [], [], [], [], []
    for p in by_sz[rep_sz]:
        pts = np.asarray(p["vertices"], dtype=np.float64)
        poly = Polygon(pts)
        minx, miny, maxx, maxy = poly.bounds
        dx, dy = maxx - minx, maxy - miny
        a = poly.area
        ch = poly.convex_hull.area
        sol = a / ch if ch > 0 else 1.0
        cx, cy = 0.5 * (minx + maxx), 0.5 * (miny + maxy)
        poly_r = Polygon(np.column_stack([2.0 * cx - pts[:, 0], 2.0 * cy - pts[:, 1]]))
        iou = poly.intersection(poly_r).area / max(poly.union(poly_r).area, 1e-9)
        for _ in range(int(p["quantity"])):
            areas.append(a)
            dxs.append(dx)
            dys.append(dy)
            sols.append(sol)
            iou180s.append(iou)

    max_dy_any = max(
        Polygon(p["vertices"]).bounds[3] - Polygon(p["vertices"]).bounds[1]
        for sz in active_ordered
        for p in by_sz[sz]
    )
    max_dx_any = max(
        Polygon(p["vertices"]).bounds[2] - Polygon(p["vertices"]).bounds[0]
        for sz in active_ordered
        for p in by_sz[sz]
    )
    gt_half_w_maxsz = sum(
        int(p["quantity"])
        for p in by_sz[max_sz]
        if (Polygon(p["vertices"]).bounds[3] - Polygon(p["vertices"]).bounds[1]) > 0.5 * W
    )

    tot_a_rep = sum(areas)
    w_sol = sum(a * s for a, s in zip(areas, sols)) / tot_a_rep
    w_iou180 = sum(a * u for a, u in zip(areas, iou180s)) / tot_a_rep
    ord_vals = list(active_order.values())
    gcd_v = math.gcd(*ord_vals)
    tot_ord = sum(ord_vals)
    skew = max(ord_vals) / min(ord_vals)
    tot_area_m2 = sum(sz_areas[s] * q for s, q in active_order.items()) / 1e6
    n_types = len(by_sz[rep_sz])
    n_pcs = sum(int(p["quantity"]) for p in by_sz[rep_sz])
    nfp_set1way_types = 2 * n_types * len(active_ordered)

    return {
        "name": name,
        "group": group,
        "W": int(W),
        "D_active": len(active_ordered),
        "zero_sizes": zero_sizes,
        "total_order": tot_ord,
        "gcd": gcd_v,
        "skew": round(skew, 2),
        "types_per_size": n_types,
        "pcs_per_size": n_pcs,
        "nfp_set1way_types": nfp_set1way_types,
        "max_dx_mm": round(max_dx_any, 1),
        "max_dy_pct_W": round(max_dy_any / W * 100.0, 1),
        "pcs_gt_half_W_maxsz": gt_half_w_maxsz,
        "w_solidity": round(w_sol, 3),
        "min_solidity": round(min(sols), 3),
        "w_iou180": round(w_iou180, 3),
        "area_ratio_max_min": round(max(areas) / min(areas), 1),
        "area_rep_m2": round(sz_areas[rep_sz] / 1e6, 3),
        "total_area_m2": round(tot_area_m2, 1),
    }


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    datasets = build_all_datasets()
    rows: list[dict[str, Any]] = []

    for fname, group, note, data in datasets:
        stats = audit_dataset(fname, group, data)
        stats["note"] = note
        out_path = OUT_DIR / fname
        out_path.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
        rows.append(stats)

    print(f"Successfully generated and audited {len(rows)} datasets in {OUT_DIR}:\n")
    hdr = (
        f"{'Dataset':36s} {'Grp':5s} {'W':4s} {'D':2s} {'Ord':5s} {'GCD':3s} {'Skew':5s} "
        f"{'Typ/Pc':6s} {'NFP2x':5s} {'MaxDX':6s} {'Dy%W':5s} {'>W/2':4s} {'Sol':5s} {'IoU':5s} {'A/set':5s} {'Max/MinA':8s}"
    )
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        grp_s = "Way1" if r["group"] == "way1_hybrid" else "Way2"
        d_s = f"{r['D_active']}" + ("+" if r["zero_sizes"] else "")
        print(
            f"{r['name']:36s} {grp_s:5s} {r['W']:4d} {d_s:2s} {r['total_order']:5d} {r['gcd']:3d} "
            f"{r['skew']:5.1f} {r['types_per_size']:2d}/{r['pcs_per_size']:<3d} {r['nfp_set1way_types']:5d} "
            f"{r['max_dx_mm']:6.1f} {r['max_dy_pct_W']:5.1f} {r['pcs_gt_half_W_maxsz']:4d} "
            f"{r['w_solidity']:5.3f} {r['w_iou180']:5.3f} {r['area_rep_m2']:5.2f} {r['area_ratio_max_min']:7.1f}x"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
