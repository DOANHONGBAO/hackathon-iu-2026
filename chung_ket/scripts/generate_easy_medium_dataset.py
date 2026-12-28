#!/usr/bin/env python3
"""Deterministic generator for 5 Easy + 5 Medium Realistic Holdout Benchmark Datasets.

Calibrated empirically against the Easy vs. Medium tiers of the 10 official Hackathon
datasets (`data/dataset-FinalHackathon-main/`) across `official_main`, `short_mix`,
and `B0_marker` benchmarks:

  - 5 Easy datasets (`data/dataset-easy-realistic/`):
      Target band: free_180 ~ 87.5%–92.5%, all_one_way ~ 85.5%–90.5%, ModeGap <= 2.5%,
      convex/clean shapes (w_sol >= 0.93), 0 pieces > W/2, clean factory orders.
      E1_basic_tee_crewneck.json       : Parametric Bezier basic crewneck tee (7 types / 8 pcs, W=1600, 4 sizes, gcd=30)
      E2_boxy_shorts_z80252_wide.json  : Pure CAD Z80252 (XS..L) on wide W=1560mm, 21 types/23 pcs, gcd=40
      E3_straight_chino_282626_3sz.json: Pure CAD 282626 (S/M/L, 2:3:2 golden ratio, gcd=120) on W=1540mm
      E4_workshirt_in51_1580.json      : Pure CAD IN51 (S..XL, 23 boxy pcs/set) on W=1580mm, gcd=25
      E5_knit_top_54304_balanced.json  : Pure CAD 54304 (XS..L, symmetric 2:3:3:2, gcd=90) on W=1550mm

  - 5 Medium datasets (`data/dataset-medium-realistic/`):
      Target band: free_180 ~ 82.5%–87.5%, all_one_way ~ 76.0%–84.5%, real ModeGap (+2.5%..+7.0%),
      1 wide piece (55–82% W) or moderate concavity/asymmetry (w_sol ~ 0.87–0.92), moderate skew (2.9x–4.2x),
      4–5 sizes, mixed gcd (1, 2, 3, 5), real short-table / tight-set sensitivity.
      M1_tapered_jeans_228_5sizes.json       : Pure CAD 228 graded XS..XL on W=1460mm, WB=68% W, big ModeGap, gcd=5
      M2_mid_trouser_ppj_5sizes.json         : Pure CAD PPJ-QJM-002-100CT graded XS..XL on W=1440mm, gcd=1, skew=3.2x, short-table sensitive
      M3_compact_short_232161_5sizes.json    : Pure CAD 232161 graded XS..XL on W=1420mm, WB=65% W, gcd=2, severe 1-set drop
      M4_tailored_trouser_44720_1440.json    : Pure CAD 44720 (S..XL) on W=1440mm, large 1.67 m²/set, gcd=3
      M5_raglan_hoodie_parametric.json       : Parametric Bezier raglan hoodie (13 types/15 pcs, curved hood & sleeves), W=1480mm, 5 sizes, gcd=5

Usage:
  .venv/bin/python scripts/generate_easy_medium_dataset.py
"""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np
from shapely.geometry import Polygon

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

SRC_DIR = REPO_ROOT / "data" / "dataset-FinalHackathon-main"
EASY_DIR = REPO_ROOT / "data" / "dataset-easy-realistic"
MED_DIR = REPO_ROOT / "data" / "dataset-medium-realistic"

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
# Standalone Geometry & Real-CAD Grading Helpers (no external repo dependencies)
# ==============================================================================

def _signed_area(pts: np.ndarray) -> float:
    x = pts[:, 0]
    y = pts[:, 1]
    return 0.5 * float(np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y))


def clean_polygon(pts: np.ndarray | list[list[float]], *, min_dup_tol: float = 0.05) -> list[list[float]]:
    arr = np.asarray(pts, dtype=np.float64)
    if arr.ndim != 2 or arr.shape[1] != 2 or len(arr) < 3:
        raise ValueError(f"Invalid polygon shape: {arr.shape}")

    dedup: list[np.ndarray] = [arr[0]]
    for pt in arr[1:]:
        if float(np.hypot(pt[0] - dedup[-1][0], pt[1] - dedup[-1][1])) >= min_dup_tol:
            dedup.append(pt)
    if len(dedup) >= 2 and float(np.hypot(dedup[0][0] - dedup[-1][0], dedup[0][1] - dedup[-1][1])) < min_dup_tol:
        dedup.pop()
    arr = np.asarray(dedup, dtype=np.float64)

    arr[:, 0] -= float(np.min(arr[:, 0]))
    arr[:, 1] -= float(np.min(arr[:, 1]))
    if _signed_area(arr) < 0.0:
        arr = arr[::-1].copy()

    arr = np.round(arr, 3)
    arr[np.abs(arr) < 1e-9] = 0.0
    arr[:, 0] = np.round(arr[:, 0] - float(np.min(arr[:, 0])), 3)
    arr[:, 1] = np.round(arr[:, 1] - float(np.min(arr[:, 1])), 3)

    final: list[list[float]] = []
    for x, y in arr.tolist():
        if not final or math.hypot(x - final[-1][0], y - final[-1][1]) >= 1e-3:
            final.append([x, y])
    if len(final) >= 2 and math.hypot(final[0][0] - final[-1][0], final[0][1] - final[-1][1]) < 1e-3:
        final.pop()

    poly = Polygon(final)
    if not poly.is_valid or not poly.is_simple or poly.area <= 20.0 or not poly.exterior.is_ccw:
        raise ValueError(
            f"Cleaned polygon failed validity: valid={poly.is_valid}, simple={poly.is_simple}, "
            f"area={poly.area:.2f}, ccw={poly.exterior.is_ccw}"
        )
    return final


def mirror_y_ccw(pts: list[list[float]]) -> list[list[float]]:
    arr = np.asarray(pts, dtype=np.float64)
    max_y = float(np.max(arr[:, 1]))
    mir = np.column_stack([arr[:, 0], max_y - arr[:, 1]])[::-1].copy()
    return clean_polygon(mir)


def cubic_bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    p3: tuple[float, float],
    n: int,
) -> list[tuple[float, float]]:
    ts = np.linspace(0.0, 1.0, n)
    pts: list[tuple[float, float]] = []
    for t in ts:
        u = 1.0 - t
        x = (u**3) * p0[0] + 3 * (u**2) * t * p1[0] + 3 * u * (t**2) * p2[0] + (t**3) * p3[0]
        y = (u**3) * p0[1] + 3 * (u**2) * t * p1[1] + 3 * u * (t**2) * p2[1] + (t**3) * p3[1]
        pts.append((float(x), float(y)))
    return pts


def quad_bezier(
    p0: tuple[float, float],
    p1: tuple[float, float],
    p2: tuple[float, float],
    n: int,
) -> list[tuple[float, float]]:
    ts = np.linspace(0.0, 1.0, n)
    pts: list[tuple[float, float]] = []
    for t in ts:
        u = 1.0 - t
        x = (u**2) * p0[0] + 2 * u * t * p1[0] + (t**2) * p2[0]
        y = (u**2) * p0[1] + 2 * u * t * p1[1] + (t**2) * p2[1]
        pts.append((float(x), float(y)))
    return pts


def stitch_segments(segments: list[list[tuple[float, float]]]) -> list[list[float]]:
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


def extrapolate_real_cad_pieces(raw: dict[str, Any], target_sizes: list[str]) -> list[dict[str, Any]]:
    """Preserve real S/M/L/XL vertices verbatim and extrapolate XS/XXL smoothly via OLS linear grading."""
    by_id: dict[str, dict[str, np.ndarray]] = {}
    qty_by_id: dict[str, int] = {}
    ordered_ids: list[str] = []

    for p in raw["pieces"]:
        pid = str(p["id"])
        if pid not in by_id:
            by_id[pid] = {}
            qty_by_id[pid] = int(p["quantity"])
            ordered_ids.append(pid)
        by_id[pid][str(p["size"])] = np.asarray(p["vertices"], dtype=np.float64)

    base_sizes = ["S", "M", "L", "XL"]
    ts = np.array([0.0, 1.0, 2.0, 3.0], dtype=np.float64)
    t_mean = 1.5
    denom = float(np.sum((ts - t_mean) ** 2))

    out_pieces: list[dict[str, Any]] = []
    for sz in target_sizes:
        t_target = SIZE_T[sz]
        for pid in ordered_ids:
            mp = by_id[pid]
            if sz in mp:
                verts = [[round(float(x), 3), round(float(y), 3)] for x, y in mp[sz].tolist()]
            else:
                stack = np.stack([mp[s] for s in base_sizes], axis=0)
                b = np.tensordot(ts - t_mean, stack, axes=(0, 0)) / denom
                a = np.mean(stack, axis=0) - b * t_mean
                cand = a + b * t_target
                cand[:, 0] -= float(np.min(cand[:, 0]))
                cand[:, 1] -= float(np.min(cand[:, 1]))
                poly = Polygon(cand)
                if poly.is_valid and poly.is_simple and poly.area > 50.0 and poly.exterior.is_ccw:
                    verts = clean_polygon(cand, min_dup_tol=0.01)
                else:
                    ref_sz = "XL" if t_target > 3.0 else "S"
                    steps = t_target - SIZE_T[ref_sz]
                    ref_pts = mp[ref_sz].copy()
                    dxs = [float(np.ptp(mp[s][:, 0])) for s in base_sizes]
                    dys = [float(np.ptp(mp[s][:, 1])) for s in base_sizes]
                    gx = float(np.median([dxs[i + 1] / max(dxs[i], 1.0) for i in range(3)]))
                    gy = float(np.median([dys[i + 1] / max(dys[i], 1.0) for i in range(3)]))
                    pts = np.column_stack([ref_pts[:, 0] * (gx**steps), ref_pts[:, 1] * (gy**steps)])
                    verts = clean_polygon(pts, min_dup_tol=0.01)
            out_pieces.append(
                {
                    "id": pid,
                    "size": sz,
                    "quantity": qty_by_id[pid],
                    "vertices": verts,
                }
            )
    return out_pieces


# ==============================================================================
# Parametric Bezier CAD Garments: E1 (Basic Crewneck Tee) & M5 (Raglan Hoodie)
# ==============================================================================

def _build_e1_basic_tee_size(sz: str) -> list[dict[str, Any]]:
    """Build a realistic boxy crewneck T-shirt (7 types / 8 pcs/set, convex & high-efficiency Easy tier)."""
    t = SIZE_T[sz] - 1.0  # S=-1, M=0, L=+1, XL=+2
    L = 690.0 + 22.0 * t        # shirt length along X
    W_body = 505.0 + 26.0 * t   # full unfolded torso width along Y (~479..557mm <= 35% of W=1600)
    w_sh = W_body * 0.84        # shoulder-to-shoulder span
    w_nk = 175.0 + 7.0 * t      # crewneck opening width
    x_sh = 28.0 + 1.5 * t       # shoulder slope drop
    x_arm = 215.0 + 8.0 * t     # armhole depth
    mid = W_body * 0.5

    pieces: list[dict[str, Any]] = []

    def add_one(pid: str, pts: list[list[float]], qty: int = 1) -> None:
        pieces.append({"id": pid, "size": sz, "quantity": qty, "vertices": pts})

    def add_pair(pid: str, pts: list[list[float]], qty: int = 1) -> None:
        pieces.append({"id": pid, "size": sz, "quantity": qty, "vertices": pts})
        pieces.append({"id": f"{pid}-DX", "size": sz, "quantity": qty, "vertices": mirror_y_ccw(pts)})

    # 1. FRONT: Unfolded boxy crewneck front torso (symmetric across Y, shallow neck & armhole curves -> w_sol ~ 0.96)
    nk_dip_f = 78.0 + 3.0 * t
    front = stitch_segments([
        [(x_arm, 0.0), (L, 0.0), (L, W_body), (x_arm, W_body)],
        # Upper armhole curve -> upper shoulder
        cubic_bezier((x_arm, W_body), (x_arm - 52.0, W_body - 12.0), (x_sh + 68.0, mid + w_sh * 0.50), (x_sh, mid + w_sh * 0.50), 9),
        [(x_sh, mid + w_sh * 0.50), (0.0, mid + w_nk * 0.50)],
        # Smooth scoop crewneck
        cubic_bezier((0.0, mid + w_nk * 0.50), (nk_dip_f * 0.92, mid + w_nk * 0.28), (nk_dip_f * 0.92, mid - w_nk * 0.28), (0.0, mid - w_nk * 0.50), 10),
        [(0.0, mid - w_nk * 0.50), (x_sh, mid - w_sh * 0.50)],
        # Lower armhole curve back to side seam
        cubic_bezier((x_sh, mid - w_sh * 0.50), (x_sh + 68.0, mid - w_sh * 0.50), (x_arm - 52.0, 12.0), (x_arm, 0.0), 9),
    ])
    add_one("FRONT", front)

    # 2. BACK: Unfolded back torso (shallower back neckline)
    nk_dip_b = 26.0 + 1.0 * t
    back = stitch_segments([
        [(x_arm, 0.0), (L + 10.0, 0.0), (L + 10.0, W_body), (x_arm, W_body)],
        cubic_bezier((x_arm, W_body), (x_arm - 48.0, W_body - 10.0), (x_sh + 64.0, mid + w_sh * 0.50), (x_sh, mid + w_sh * 0.50), 9),
        [(x_sh, mid + w_sh * 0.50), (0.0, mid + w_nk * 0.50)],
        quad_bezier((0.0, mid + w_nk * 0.50), (nk_dip_b * 1.4, mid), (0.0, mid - w_nk * 0.50), 8),
        [(0.0, mid - w_nk * 0.50), (x_sh, mid - w_sh * 0.50)],
        cubic_bezier((x_sh, mid - w_sh * 0.50), (x_sh + 64.0, mid - w_sh * 0.50), (x_arm - 48.0, 10.0), (x_arm, 0.0), 9),
    ])
    add_one("BACK", back)

    # 3. SLEEVE (& -DX): Short set-in T-shirt sleeve (shallow rounded sleeve cap, clean straight hem)
    slv_l = 235.0 + 9.0 * t
    slv_w = 375.0 + 18.0 * t
    cuff_w = 325.0 + 15.0 * t
    off = 0.5 * (slv_w - cuff_w)
    cap_x = 92.0 + 4.0 * t
    slv = stitch_segments([
        [(cap_x, 0.0), (slv_l, off), (slv_l, slv_w - off), (cap_x, slv_w)],
        cubic_bezier((cap_x, slv_w), (cap_x * 0.55, slv_w * 0.82), (0.0, slv_w * 0.70), (0.0, slv_w * 0.50), 8),
        cubic_bezier((0.0, slv_w * 0.50), (0.0, slv_w * 0.30), (cap_x * 0.55, slv_w * 0.18), (cap_x, 0.0), 8),
    ])
    add_pair("SLEEVE", slv)

    # 4. NECK_RIB: Rectangular knit rib collar band
    nr_l = 485.0 + 18.0 * t
    nr_w = 44.0
    add_one("NECK_RIB", clean_polygon([[0.0, 0.0], [nr_l, 0.0], [nr_l, nr_w], [0.0, nr_w]]))

    # 5. CUFF_RIB (qty=2): Short sleeve hem/cuff rib strip
    cr_l = 325.0 + 15.0 * t
    cr_w = 42.0
    add_one("CUFF_RIB", clean_polygon([[0.0, 0.0], [cr_l, 0.0], [cr_l, cr_w], [0.0, cr_w]]), qty=2)

    # 6. CHEST_PKT: Classic pointed-bottom chest pocket
    pk_l = 132.0 + 3.5 * t
    pk_w = 116.0 + 3.0 * t
    add_one(
        "CHEST_PKT",
        clean_polygon([[0.0, 0.0], [pk_l - 18.0, 0.0], [pk_l, pk_w * 0.5], [pk_l - 18.0, pk_w], [0.0, pk_w]]),
    )

    return pieces


def _build_m5_raglan_hoodie_size(sz: str) -> list[dict[str, Any]]:
    """Build a realistic mid-difficulty Raglan Pullover Hoodie (12 types / 14 pcs/set).

    Features authentic medium-complexity garment geometry:
    - Raglan diagonal front & back torsos (`w_body ~ 520..620 mm`, slanted armholes)
    - Curved S-profile raglan long sleeves (`SLV_RAGLAN` & `-DX`)
    - Curved D-shaped 2-piece hood panels (`HOOD` & `-DX`, `HOOD_LIN` & `-DX`) with concave face opening
    - Trapezoidal kangaroo front pocket (`KANGAROO_PKT`) with angled hand-entry cutouts
    - Wide rib waistband (`RIB_HEM` ~ `880..1040 mm` along Y -> ~60–70% of W=1480mm!) + cuffs + hood gusset
    """
    t = SIZE_T[sz] - 1.5  # S=-1.5, M=-0.5, L=+0.5, XL=+1.5, XXL=+2.5
    L = 655.0 + 22.0 * t
    W_body = 555.0 + 26.0 * t   # chest width (~516..620 mm)
    w_hem = W_body * 0.92
    w_nk = 195.0 + 7.0 * t
    x_arm = 258.0 + 9.0 * t
    mid = W_body * 0.5
    off_h = 0.5 * (W_body - w_hem)

    pieces: list[dict[str, Any]] = []

    def add_one(pid: str, pts: list[list[float]], qty: int = 1) -> None:
        pieces.append({"id": pid, "size": sz, "quantity": qty, "vertices": pts})

    def add_pair(pid: str, pts: list[list[float]], qty: int = 1) -> None:
        pieces.append({"id": pid, "size": sz, "quantity": qty, "vertices": pts})
        pieces.append({"id": f"{pid}-DX", "size": sz, "quantity": qty, "vertices": mirror_y_ccw(pts)})

    # 1. BODY_FR: Raglan front torso (deep diagonal concave raglan lines + front neck scoop)
    nk_f = 84.0 + 3.0 * t
    body_fr = stitch_segments([
        [(x_arm, 0.0), (L, off_h), (L, W_body - off_h), (x_arm, W_body)],
        # Diagonal concave raglan armhole up to collar
        cubic_bezier((x_arm, W_body), (x_arm * 0.66, W_body * 0.80), (x_arm * 0.30, mid + w_nk * 0.62), (0.0, mid + w_nk * 0.50), 10),
        # Concave hood neckline scoop
        cubic_bezier((0.0, mid + w_nk * 0.50), (nk_f * 0.95, mid + w_nk * 0.25), (nk_f * 0.95, mid - w_nk * 0.25), (0.0, mid - w_nk * 0.50), 10),
        # Lower raglan armhole
        cubic_bezier((0.0, mid - w_nk * 0.50), (x_arm * 0.30, mid - w_nk * 0.62), (x_arm * 0.66, W_body * 0.20), (x_arm, 0.0), 10),
    ])
    add_one("BODY_FR", body_fr)

    # 2. BODY_BK: Raglan back torso (slightly longer, shallower back neck)
    nk_b = 30.0 + 1.0 * t
    body_bk = stitch_segments([
        [(x_arm + 10.0, 0.0), (L + 16.0, off_h), (L + 16.0, W_body - off_h), (x_arm + 10.0, W_body)],
        cubic_bezier((x_arm + 10.0, W_body), (x_arm * 0.68, W_body * 0.82), (x_arm * 0.32, mid + w_nk * 0.62), (0.0, mid + w_nk * 0.50), 10),
        quad_bezier((0.0, mid + w_nk * 0.50), (nk_b * 1.4, mid), (0.0, mid - w_nk * 0.50), 8),
        cubic_bezier((0.0, mid - w_nk * 0.50), (x_arm * 0.32, mid - w_nk * 0.62), (x_arm * 0.68, W_body * 0.18), (x_arm + 10.0, 0.0), 10),
    ])
    add_one("BODY_BK", body_bk)

    # 3. SLV_RAGLAN (& -DX): Long tapered raglan sleeve (asymmetric front/back raglan slant + darted shoulder tip)
    slv_l = 745.0 + 22.0 * t
    slv_w = 395.0 + 18.0 * t
    cuff_w = 225.0 + 10.0 * t
    slv = stitch_segments([
        cubic_bezier((230.0, 0.0), (420.0, 46.0), (600.0, 68.0), (slv_l, 78.0), 10),
        [(slv_l, 78.0), (slv_l, 78.0 + cuff_w)],
        cubic_bezier((slv_l, 78.0 + cuff_w), (595.0, slv_w * 0.84), (410.0, slv_w * 0.92), (245.0, slv_w), 10),
        # Back raglan armhole curve -> narrow shoulder neck edge
        cubic_bezier((245.0, slv_w), (155.0, slv_w * 0.82), (75.0, slv_w * 0.66), (0.0, slv_w * 0.58), 10),
        [(0.0, slv_w * 0.58), (12.0, slv_w * 0.41)],
        # Front raglan armhole curve (deeper curve -> asymmetric!)
        cubic_bezier((12.0, slv_w * 0.41), (90.0, slv_w * 0.28), (165.0, slv_w * 0.14), (230.0, 0.0), 10),
    ])
    add_pair("SLV_RAGLAN", slv)

    # 4. HOOD (& -DX): Curved D-shaped outer hood panel with concave neckline & front overlap
    hd_l = 375.0 + 10.0 * t
    hd_w = 278.0 + 8.0 * t
    hood = stitch_segments([
        # Concave bottom neckline seam
        cubic_bezier((24.0, 26.0), (hd_l * 0.42, 54.0), (hd_l * 0.78, 18.0), (hd_l, 0.0), 10),
        # Front face opening (gentle curve)
        quad_bezier((hd_l, 0.0), (hd_l + 14.0, hd_w * 0.48), (hd_l - 12.0, hd_w * 0.96), 10),
        # Crown & back of hood sweeping curve
        cubic_bezier((hd_l - 12.0, hd_w * 0.96), (hd_l * 0.45, hd_w * 1.08), (0.0, hd_w * 0.90), (0.0, hd_w * 0.48), 12),
        cubic_bezier((0.0, hd_w * 0.48), (0.0, hd_w * 0.24), (10.0, 48.0), (24.0, 26.0), 8),
    ])
    add_pair("HOOD", hood)

    # 5. HOOD_LIN (& -DX): Slightly smaller inner hood lining panel
    hl_l = hd_l * 0.94
    hl_w = hd_w * 0.94
    hood_lin = stitch_segments([
        cubic_bezier((20.0, 22.0), (hl_l * 0.42, 48.0), (hl_l * 0.78, 16.0), (hl_l, 0.0), 10),
        quad_bezier((hl_l, 0.0), (hl_l + 10.0, hl_w * 0.48), (hl_l - 10.0, hl_w * 0.96), 10),
        cubic_bezier((hl_l - 10.0, hl_w * 0.96), (hl_l * 0.45, hl_w * 1.06), (0.0, hl_w * 0.88), (0.0, hl_w * 0.46), 12),
        cubic_bezier((0.0, hl_w * 0.46), (0.0, hl_w * 0.22), (8.0, 42.0), (20.0, 22.0), 8),
    ])
    add_pair("HOOD_LIN", hood_lin)

    # 6. KANGAROO_PKT: Classic hoodie kangaroo front pocket (angled hand cutouts -> concave silhouette)
    kp_x = 225.0 + 7.0 * t
    kp_w = 385.0 + 16.0 * t
    kp_top = 245.0 + 10.0 * t
    off_k = 0.5 * (kp_w - kp_top)
    hand_x = 135.0 + 4.0 * t
    kang = stitch_segments([
        [(0.0, off_k), (hand_x, 12.0), (hand_x + 16.0, 0.0), (kp_x, 0.0), (kp_x, kp_w),
         (hand_x + 16.0, kp_w), (hand_x, kp_w - 12.0), (0.0, kp_w - off_k)],
    ])
    add_one("KANGAROO_PKT", kang)

    # 7. RIB_HEM: Wide bottom waistband rib oriented along Y (~920..1080mm = 62–73% of W=1480mm -> real Y-width constraint!)
    rh_x = 115.0 + 2.5 * t
    rh_y = 955.0 + 42.0 * t  # ~892 .. 1060 mm
    add_one("RIB_HEM", clean_polygon([[0.0, 0.0], [rh_x, 0.0], [rh_x, rh_y], [0.0, rh_y]]))

    # 8. RIB_CUFF (qty=2): Rib wrist cuffs
    rc_x = 110.0 + 2.0 * t
    rc_y = 215.0 + 9.0 * t
    add_one("RIB_CUFF", clean_polygon([[0.0, 0.0], [rc_x, 0.0], [rc_x, rc_y], [0.0, rc_y]]), qty=2)

    # 9. HOOD_GUSSET: Center hood crown strip
    hg_l = 520.0 + 14.0 * t
    hg_w = 78.0 + 2.5 * t
    add_one(
        "HOOD_GUSSET",
        stitch_segments([
            quad_bezier((0.0, 8.0), (hg_l * 0.5, 0.0), (hg_l, 8.0), 8),
            [(hg_l, 8.0), (hg_l, hg_w - 8.0)],
            quad_bezier((hg_l, hg_w - 8.0), (hg_l * 0.5, hg_w), (0.0, hg_w - 8.0), 8),
            [(0.0, hg_w - 8.0), (0.0, 8.0)],
        ]),
    )

    # 10. PKT_TRIM (qty=2): Angled pocket opening rib bindings
    pt_l = 165.0 + 5.0 * t
    pt_w = 34.0
    add_one("PKT_TRIM", clean_polygon([[0.0, 0.0], [pt_l, 0.0], [pt_l - 12.0, pt_w], [12.0, pt_w]]), qty=2)

    return pieces


# ==============================================================================
# Build 5 Easy + 5 Medium Datasets
# ==============================================================================

def build_easy_datasets() -> list[tuple[str, str, dict[str, Any]]]:
    datasets: list[tuple[str, str, dict[str, Any]]] = []

    # E1: Parametric Bezier basic crewneck tee (7 types / 8 pcs, W=1600, 4 sizes, gcd=30)
    e1_sizes = ["S", "M", "L", "XL"]
    e1_pcs: list[dict[str, Any]] = []
    for sz in e1_sizes:
        e1_pcs.extend(_build_e1_basic_tee_size(sz))
    datasets.append((
        "E1_basic_tee_crewneck.json",
        "Parametric Bezier basic crewneck tee (7 types/8 pcs), boxy & symmetric, W=1600mm, gcd=30",
        {
            "W": 1600,
            "order": {"S": 180, "M": 270, "L": 240, "XL": 150},
            "pieces": e1_pcs,
        },
    ))

    # E2: Pure CAD Z80252 (easiest BTC garment) on wide W=1560mm, XS..L, gcd=40
    raw_z = load_real_cad("Z80252.json")
    datasets.append((
        "E2_boxy_shorts_z80252_wide.json",
        "Pure CAD Z80252 (XS..L) on wide W=1560mm, compact convex pieces (max_dy=24% W), gcd=40",
        {
            "W": 1560,
            "order": {"XS": 160, "S": 280, "M": 280, "L": 200},
            "pieces": extrapolate_real_cad_pieces(raw_z, ["XS", "S", "M", "L"]),
        },
    ))

    # E3: Pure CAD 282626 (straight-leg chino) 3 sizes S/M/L, exact 2:3:2 ratio (gcd=120), W=1540mm
    raw_282626 = load_real_cad("282626.json")
    datasets.append((
        "E3_straight_chino_282626_3sz.json",
        "Pure CAD 282626 (3 sizes S/M/L), golden 2:3:2 ratio (gcd=120), W=1540mm, 0 pieces > W/2",
        {
            "W": 1540,
            "order": {"S": 240, "M": 360, "L": 240},
            "pieces": extrapolate_real_cad_pieces(raw_282626, ["S", "M", "L"]),
        },
    ))

    # E4: Pure CAD IN51 (23 boxy workshirt pieces) on W=1580mm, S..XL, gcd=25
    raw_in51 = load_real_cad("IN51.json")
    datasets.append((
        "E4_workshirt_in51_1580.json",
        "Pure CAD IN51 (23 boxy pieces/set, bb_fill=0.913) on W=1580mm, S..XL, gcd=25",
        {
            "W": 1580,
            "order": {"S": 150, "M": 225, "L": 200, "XL": 125},
            "pieces": extrapolate_real_cad_pieces(raw_in51, ["S", "M", "L", "XL"]),
        },
    ))

    # E5: Pure CAD 54304 (symmetric knit top) on W=1580mm (0 pcs > W/2), XS..L, symmetric 2:3:3:2 (gcd=90)
    raw_54304 = load_real_cad("54304.json")
    datasets.append((
        "E5_knit_top_54304_balanced.json",
        "Pure CAD 54304 (XS..L) on W=1580mm, symmetric 2:3:3:2 order (gcd=90), 0 pieces > W/2, flat mode gap",
        {
            "W": 1580,
            "order": {"XS": 180, "S": 270, "M": 270, "L": 180},
            "pieces": extrapolate_real_cad_pieces(raw_54304, ["XS", "S", "M", "L"]),
        },
    ))

    return datasets


def build_medium_datasets() -> list[tuple[str, str, dict[str, Any]]]:
    datasets: list[tuple[str, str, dict[str, Any]]] = []

    # M1: Pure CAD 228 graded XS..XL on W=1460mm, WB up to 68% W, big ModeGap, gcd=5
    raw_228 = load_real_cad("228.json")
    datasets.append((
        "M1_tapered_jeans_228_5sizes.json",
        "Pure CAD 228 graded XS..XL (5 sizes) on W=1460mm; WB=68% W, strong orientation ModeGap, gcd=5",
        {
            "W": 1460,
            "order": {"XS": 85, "S": 195, "M": 255, "L": 185, "XL": 105},
            "pieces": extrapolate_real_cad_pieces(raw_228, ["XS", "S", "M", "L", "XL"]),
        },
    ))

    # M2: Pure CAD PPJ-QJM-002-100CT (true middle BTC trouser, strong table/sets sensitivity) graded XS..XL on W=1440mm, gcd=1
    raw_ppj = load_real_cad("PPJ-QJM-002-100CT.json")
    datasets.append((
        "M2_mid_trouser_ppj_5sizes.json",
        "Pure CAD PPJ-QJM-002-100CT graded XS..XL (5 sizes) on W=1440mm; long 1.11m strips, short-table sensitive, gcd=1, skew=3.2x",
        {
            "W": 1440,
            "order": {"XS": 73, "S": 181, "M": 233, "L": 197, "XL": 113},
            "pieces": extrapolate_real_cad_pieces(raw_ppj, ["XS", "S", "M", "L", "XL"]),
        },
    ))

    # M3: Pure CAD 232161 (true middle BTC short, WB=65% W, massive 1-set drop) graded XS..XL on W=1420mm, gcd=2
    raw_232161 = load_real_cad("232161.json")
    datasets.append((
        "M3_compact_short_232161_5sizes.json",
        "Pure CAD 232161 graded XS..XL (5 sizes) on W=1420mm; compact sets + wide WB=65% W, severe 1-set drop, gcd=2",
        {
            "W": 1420,
            "order": {"XS": 114, "S": 248, "M": 326, "L": 212, "XL": 106},
            "pieces": extrapolate_real_cad_pieces(raw_232161, ["XS", "S", "M", "L", "XL"]),
        },
    ))

    # M4: Pure CAD 44720 (large 1.67 m²/set trouser) on W=1440mm, WBIN=78% W, gcd=3, skew=3.4x
    raw_44720 = load_real_cad("44720.json")
    datasets.append((
        "M4_tailored_trouser_44720_1440.json",
        "Pure CAD 44720 (S..XL) on W=1440mm; large area/set (1.67 m²), WBIN=78% W, short-table sensitive, gcd=3",
        {
            "W": 1440,
            "order": {"S": 183, "M": 237, "L": 141, "XL": 69},
            "pieces": extrapolate_real_cad_pieces(raw_44720, ["S", "M", "L", "XL"]),
        },
    ))

    # M5: Parametric Bezier raglan pullover hoodie (12 types / 14 pcs), W=1480mm, 5 sizes S..XXL, gcd=5
    m5_sizes = ["S", "M", "L", "XL", "XXL"]
    m5_pcs: list[dict[str, Any]] = []
    for sz in m5_sizes:
        m5_pcs.extend(_build_m5_raglan_hoodie_size(sz))
    datasets.append((
        "M5_raglan_hoodie_parametric.json",
        "Parametric Bezier raglan hoodie (12 types/14 pcs: curved hood, raglan sleeves, kangaroo pocket, RIB_HEM=72% W), W=1480mm, 5 sizes",
        {
            "W": 1480,
            "order": {"S": 95, "M": 240, "L": 275, "XL": 165, "XXL": 65},
            "pieces": m5_pcs,
        },
    ))

    return datasets


# ==============================================================================
# Strict Audit & Summary Table
# ==============================================================================

def audit_dataset(name: str, tier: str, d: dict[str, Any]) -> dict[str, Any]:
    W = float(d["W"])
    order = {str(s): int(q) for s, q in d["order"].items() if int(q) > 0}
    pieces = d["pieces"]
    assert W > 0 and order

    by_sz: dict[str, list[dict[str, Any]]] = {}
    for p in pieces:
        sz = str(p["size"])
        poly = Polygon(p["vertices"])
        assert poly.is_valid and poly.is_simple, f"{name}: invalid {sz}/{p['id']}"
        assert poly.exterior.is_ccw, f"{name}: non-CCW {sz}/{p['id']}"
        assert poly.area > 20.0, f"{name}: tiny area {sz}/{p['id']}"
        minx, miny, maxx, maxy = poly.bounds
        assert abs(minx) <= 0.01 and abs(miny) <= 0.01, f"{name}: not origin-shifted {sz}/{p['id']}"
        assert maxy <= W - 15.0, f"{name}: {sz}/{p['id']} dy={maxy:.1f} exceeds W-15 ({W})"
        by_sz.setdefault(sz, []).append(p)

    szs = sorted(order.keys(), key=lambda s: SIZE_T[s])
    ref = sorted((p["id"], int(p["quantity"]), len(p["vertices"])) for p in by_sz[szs[0]])
    for sz in szs[1:]:
        cur = sorted((p["id"], int(p["quantity"]), len(p["vertices"])) for p in by_sz[sz])
        assert cur == ref, f"{name}: structure mismatch {sz}"

    sz_areas = {sz: sum(Polygon(p["vertices"]).area * int(p["quantity"]) for p in by_sz[sz]) for sz in szs}
    for i in range(len(szs) - 1):
        assert sz_areas[szs[i + 1]] > sz_areas[szs[i]], f"{name}: non-monotonic area"

    rep_sz = szs[len(szs) // 2]
    max_sz = szs[-1]
    areas, sols, iou180s = [], [], []
    for p in by_sz[rep_sz]:
        pts = np.asarray(p["vertices"], dtype=np.float64)
        poly = Polygon(pts)
        minx, miny, maxx, maxy = poly.bounds
        a = poly.area
        sol = a / max(poly.convex_hull.area, 1e-9)
        cx, cy = 0.5 * (minx + maxx), 0.5 * (miny + maxy)
        poly_r = Polygon(np.column_stack([2.0 * cx - pts[:, 0], 2.0 * cy - pts[:, 1]]))
        iou = poly.intersection(poly_r).area / max(poly.union(poly_r).area, 1e-9)
        for _ in range(int(p["quantity"])):
            areas.append(a)
            sols.append(sol)
            iou180s.append(iou)

    tot_a = sum(areas)
    max_dx = max(Polygon(p["vertices"]).bounds[2] - Polygon(p["vertices"]).bounds[0] for sz in szs for p in by_sz[sz])
    max_dy = max(Polygon(p["vertices"]).bounds[3] - Polygon(p["vertices"]).bounds[1] for sz in szs for p in by_sz[sz])
    gt_half = sum(int(p["quantity"]) for p in by_sz[max_sz] if (Polygon(p["vertices"]).bounds[3] - Polygon(p["vertices"]).bounds[1]) > 0.5 * W)
    vals = list(order.values())

    return {
        "name": name,
        "tier": tier,
        "W": int(W),
        "D": len(szs),
        "ord": sum(vals),
        "gcd": math.gcd(*vals),
        "skew": round(max(vals) / min(vals), 2),
        "types": len(by_sz[rep_sz]),
        "pcs": sum(int(p["quantity"]) for p in by_sz[rep_sz]),
        "max_dx": round(max_dx, 1),
        "dy_pct": round(max_dy / W * 100.0, 1),
        "gt_half": gt_half,
        "w_sol": round(sum(a * s for a, s in zip(areas, sols)) / tot_a, 3),
        "w_iou180": round(sum(a * u for a, u in zip(areas, iou180s)) / tot_a, 3),
        "area_m2": round(sz_areas[rep_sz] / 1e6, 3),
    }


def main() -> int:
    EASY_DIR.mkdir(parents=True, exist_ok=True)
    MED_DIR.mkdir(parents=True, exist_ok=True)

    rows: list[dict[str, Any]] = []
    for tier, out_dir, builder in [
        ("Easy", EASY_DIR, build_easy_datasets),
        ("Med", MED_DIR, build_medium_datasets),
    ]:
        for fname, _note, data in builder():
            stats = audit_dataset(fname, tier, data)
            (out_dir / fname).write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
            rows.append(stats)

    print(f"Generated & audited {len(rows)} datasets (5 Easy in {EASY_DIR}, 5 Medium in {MED_DIR}):\n")
    hdr = f"{'Dataset':38s} {'Tier':4s} {'W':4s} {'D':2s} {'Ord':4s} {'GCD':3s} {'Skew':4s} {'Typ/Pc':6s} {'MaxDX':6s} {'Dy%W':5s} {'>W/2':4s} {'Sol':5s} {'IoU':5s} {'A/set':5s}"
    print(hdr)
    print("-" * len(hdr))
    for r in rows:
        print(
            f"{r['name']:38s} {r['tier']:4s} {r['W']:4d} {r['D']:2d} {r['ord']:4d} {r['gcd']:3d} "
            f"{r['skew']:4.1f} {r['types']:2d}/{r['pcs']:<3d} {r['max_dx']:6.1f} {r['dy_pct']:5.1f} "
            f"{r['gt_half']:4d} {r['w_sol']:5.3f} {r['w_iou180']:5.3f} {r['area_m2']:5.2f}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
