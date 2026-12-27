#!/usr/bin/env python3
"""Comprehensive verification suite for validator.py against Sections 1-7 of the
IT Hackathon 2026 Finals spec and all 11 official datasets."""
from __future__ import annotations

import copy
import glob
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from validator import aggregate_multi_dataset, validate_cutting_plan

DATASET_DIR = str(Path(__file__).resolve().parent / "data" / "dataset-FinalHackathon-main")
BACKENDS = (False, True)  # False = shapely, True = pure_python


def _transform(verts: list[list[float]], tx: float, ty: float, angle: int) -> list[list[float]]:
    if angle == 0:
        return [[tx + x, ty + y] for x, y in verts]
    if angle == 180:
        return [[tx - x, ty - y] for x, y in verts]
    raise ValueError(angle)


def _place_in_box(verts: list[list[float]], x0: float, y0: float, angle: int) -> tuple[list[list[float]], float, float]:
    """Place piece with bbox bottom-left at (x0, y0) at 0° or 180°, returning (placed_verts, w, h)."""
    xs = [p[0] for p in verts]
    ys = [p[1] for p in verts]
    minx, maxx = min(xs), max(xs)
    miny, maxy = min(ys), max(ys)
    w = maxx - minx
    h = maxy - miny
    if angle == 0:
        tx, ty = x0 - minx, y0 - miny
    elif angle == 180:
        tx, ty = x0 + maxx, y0 + maxy
    else:
        raise ValueError(angle)
    return _transform(verts, tx, ty, angle), w, h


def _build_shelf_plan(inp: dict, mode: str = "set_one_way", max_plies: int = 80) -> dict:
    """Build a guaranteed-valid multi-marker / multi-spread shelf-packed cutting plan
    for any official Finals dataset."""
    W = float(inp["W"])
    order = {k: int(v) for k, v in inp["order"].items() if int(v) > 0}
    by_size: dict[str, list[dict]] = {}
    for p in inp["pieces"]:
        by_size.setdefault(p["size"], []).append(p)

    # Decompose order into 1-2 markers with small set counts so nesting is super fast
    sizes = sorted(order.keys())
    g = 0
    for q in order.values():
        g = math.gcd(g, q)
    # Build two markers when order has >= 2 sizes and allows a clean split; else 1 marker
    rem = dict(order)
    marker_specs: list[tuple[dict[str, int], list[int]]] = []

    if len(sizes) >= 2 and min(rem.values()) >= 20:
        # Marker 1: 1 set of every size, spread for floor(min / 2) plies (split across spreads <= max_plies)
        p1 = min(rem.values()) // 2
        if p1 > 0:
            r1 = {sz: 1 for sz in sizes}
            for sz in sizes:
                rem[sz] -= p1
            sp1 = []
            left = p1
            while left > 0:
                take = min(left, max_plies)
                sp1.append(take)
                left -= take
            marker_specs.append((r1, sp1))

    # Remaining sizes: finish in 1 marker using GCD if small ratio, else per-size markers
    rem = {sz: q for sz, q in rem.items() if q > 0}
    if rem:
        g_rem = 0
        for q in rem.values():
            g_rem = math.gcd(g_rem, q)
        if sum(q // g_rem for q in rem.values()) <= 12:
            r2 = {sz: q // g_rem for sz, q in rem.items()}
            sp2 = []
            left = g_rem
            while left > 0:
                take = min(left, max_plies)
                sp2.append(take)
                left -= take
            marker_specs.append((r2, sp2))
        else:
            for sz, q in sorted(rem.items()):
                sp = []
                left = q
                while left > 0:
                    take = min(left, max_plies)
                    sp.append(take)
                    left -= take
                marker_specs.append(({sz: 1}, sp))

    markers = []
    placements = []
    for mid, (ratio, spreads) in enumerate(marker_specs, start=1):
        markers.append({"marker_id": mid, "spreads": spreads})
        # Simple exact vertical-column shelf packer (touching 0 mm gap!)
        col_x = 0.0
        col_w = 0.0
        cur_y = 0.0
        set_id = 0
        for sz, cnt in sorted(ratio.items()):
            for _ in range(cnt):
                set_id += 1
                set_ang = 0 if mode == "all_one_way" else (180 if set_id % 2 == 0 else 0)
                for p in by_size[sz]:
                    for copy_idx in range(p["quantity"]):
                        ang = set_ang
                        if mode == "free_180":
                            ang = 180 if (set_id + copy_idx) % 2 == 0 else 0
                        xs = [v[0] for v in p["vertices"]]
                        ys = [v[1] for v in p["vertices"]]
                        pw = max(xs) - min(xs)
                        ph = max(ys) - min(ys)
                        if cur_y + ph > W + 1e-9:
                            col_x += col_w
                            col_w = 0.0
                            cur_y = 0.0
                        placed_verts, w, h = _place_in_box(p["vertices"], col_x, cur_y, ang)
                        cur_y += h
                        col_w = max(col_w, w)
                        placements.append({
                            "marker_id": mid,
                            "set_id": set_id,
                            "size": sz,
                            "piece_id": p["id"],
                            "vertices": placed_verts,
                        })
    return {"markers": markers, "placements": placements}


def test_official_example_1() -> None:
    inp = {
        "W": 1500,
        "order": {"S": 60, "M": 30},
        "pieces": [
            {"id": "R1", "size": "S", "quantity": 1, "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
            {"id": "R1", "size": "M", "quantity": 1, "vertices": [[0, 0], [64, 0], [64, 84], [0, 84]]},
        ],
    }
    out = {
        "markers": [{"marker_id": 1, "spreads": [30]}],
        "placements": [
            {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "R1", "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
            {"marker_id": 1, "set_id": 2, "size": "S", "piece_id": "R1", "vertices": [[120, 80], [60, 80], [60, 0], [120, 0]]},
            {"marker_id": 1, "set_id": 3, "size": "M", "piece_id": "R1", "vertices": [[120, 0], [184, 0], [184, 84], [120, 84]]},
        ],
    }
    for pure in BACKENDS:
        r_set = validate_cutting_plan(inp, out, mode="set_one_way", force_pure_python=pure, elapsed_sec=12.0)
        assert r_set["valid"], f"Ex1 set_one_way failed (pure={pure}): {r_set['errors']}"
        assert r_set["markers_summary"][0]["length_mm"] == 184.0
        assert r_set["kpis"]["num_markers"] == 1
        assert r_set["kpis"]["num_spreads"] == 1
        assert abs(r_set["kpis"]["total_fabric_m"] - 184.0 * 30 / 1000.0) < 1e-6
        assert r_set["kpis"]["processing_time_min"] == 0.2
        # Check exact KPI #6 size allocation conservation
        sc = r_set["kpis"]["size_consumption_m_per_unit"]
        reconstructed = sc["S"] * 60 + sc["M"] * 30
        assert abs(reconstructed - r_set["kpis"]["total_fabric_m"]) < 1e-4

        r_free = validate_cutting_plan(inp, out, mode="free_180", force_pure_python=pure)
        assert r_free["valid"], f"Ex1 free_180 failed (pure={pure}): {r_free['errors']}"

        # Set 2 is rotated 180°, so all_one_way MUST reject it!
        r_one = validate_cutting_plan(inp, out, mode="all_one_way", force_pure_python=pure)
        assert not r_one["valid"], f"Ex1 all_one_way should reject 180° set (pure={pure})"


def test_official_example_2_ppj001() -> None:
    inp = {
        "W": 1500,
        "order": {"S": 200, "M": 275, "L": 250, "XL": 200},
        "pieces": [
            {"id": "R1", "size": "S", "quantity": 1, "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
            {"id": "R1", "size": "M", "quantity": 1, "vertices": [[0, 0], [64, 0], [64, 84], [0, 84]]},
            {"id": "R1", "size": "L", "quantity": 1, "vertices": [[0, 0], [68, 0], [68, 88], [0, 88]]},
            {"id": "R1", "size": "XL", "quantity": 1, "vertices": [[0, 0], [72, 0], [72, 92], [0, 92]]},
        ],
    }
    out = {
        "markers": [
            {"marker_id": 1, "spreads": [80]},
            {"marker_id": 2, "spreads": [40]},
            {"marker_id": 3, "spreads": [50]},
            {"marker_id": 4, "spreads": [25]},
        ],
        "placements": [
            {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "R1", "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
            {"marker_id": 1, "set_id": 2, "size": "S", "piece_id": "R1", "vertices": [[0, 80], [60, 80], [60, 160], [0, 160]]},
            {"marker_id": 1, "set_id": 3, "size": "M", "piece_id": "R1", "vertices": [[0, 160], [64, 160], [64, 244], [0, 244]]},
            {"marker_id": 1, "set_id": 4, "size": "M", "piece_id": "R1", "vertices": [[0, 244], [64, 244], [64, 328], [0, 328]]},
            {"marker_id": 1, "set_id": 5, "size": "L", "piece_id": "R1", "vertices": [[0, 328], [68, 328], [68, 416], [0, 416]]},
            {"marker_id": 1, "set_id": 6, "size": "L", "piece_id": "R1", "vertices": [[0, 416], [68, 416], [68, 504], [0, 504]]},
            {"marker_id": 1, "set_id": 7, "size": "XL", "piece_id": "R1", "vertices": [[0, 504], [72, 504], [72, 596], [0, 596]]},
            {"marker_id": 1, "set_id": 8, "size": "XL", "piece_id": "R1", "vertices": [[0, 596], [72, 596], [72, 688], [0, 688]]},
            {"marker_id": 2, "set_id": 1, "size": "S", "piece_id": "R1", "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
            {"marker_id": 2, "set_id": 2, "size": "M", "piece_id": "R1", "vertices": [[0, 80], [64, 80], [64, 164], [0, 164]]},
            {"marker_id": 2, "set_id": 3, "size": "L", "piece_id": "R1", "vertices": [[0, 164], [68, 164], [68, 252], [0, 252]]},
            {"marker_id": 2, "set_id": 4, "size": "XL", "piece_id": "R1", "vertices": [[0, 252], [72, 252], [72, 344], [0, 344]]},
            {"marker_id": 3, "set_id": 1, "size": "M", "piece_id": "R1", "vertices": [[0, 0], [64, 0], [64, 84], [0, 84]]},
            {"marker_id": 3, "set_id": 2, "size": "L", "piece_id": "R1", "vertices": [[0, 84], [68, 84], [68, 172], [0, 172]]},
            {"marker_id": 4, "set_id": 1, "size": "M", "piece_id": "R1", "vertices": [[0, 0], [64, 0], [64, 84], [0, 84]]},
        ],
    }
    expected_len_m = (72 * 80 + 72 * 40 + 68 * 50 + 64 * 25) / 1000.0
    for pure in BACKENDS:
        r = validate_cutting_plan(
            inp, out, mode="all_one_way",
            max_plies=80, max_sets=8, max_table_len=72.0,
            force_pure_python=pure,
        )
        assert r["valid"], f"Ex2 failed (pure={pure}): {r['errors']}"
        assert r["kpis"]["num_markers"] == 4
        assert r["kpis"]["num_spreads"] == 4
        assert r["kpis"]["total_products"] == 925
        assert abs(r["kpis"]["total_fabric_m"] - expected_len_m) < 1e-6
        sc = r["kpis"]["size_consumption_m_per_unit"]
        recon = sum(sc[sz] * inp["order"][sz] for sz in inp["order"])
        assert abs(recon - expected_len_m) < 1e-3
        # Tight limit failures
        r_p = validate_cutting_plan(inp, out, max_plies=79, force_pure_python=pure)
        assert not r_p["valid"] and r_p["error_count"] == 1, f"max_plies cascade bug: {r_p['errors']}"
        r_s = validate_cutting_plan(inp, out, max_sets=7, force_pure_python=pure)
        assert not r_s["valid"] and any("max_sets" in e for e in r_s["errors"])
        r_l = validate_cutting_plan(inp, out, max_table_len=71.9, force_pure_python=pure)
        assert not r_l["valid"] and any("max_table_len" in e for e in r_l["errors"])


def test_geometry_and_overlap_rules() -> None:
    # Asymmetric L-shape (so 0°, 180°, 90°, mirror are all distinct)
    L_verts = [[0, 0], [40, 0], [40, 10], [10, 10], [10, 50], [0, 50]]
    bar_h = [[0, 0], [100, 0], [100, 10], [0, 10]]
    bar_v = [[0, 0], [10, 0], [10, 100], [0, 100]]
    needle = [[0, 0], [50, 2], [0, 4]]

    inp_basic = {
        "W": 200,
        "order": {"S": 2},
        "pieces": [{"id": "L1", "size": "S", "quantity": 1, "vertices": L_verts}],
    }

    for pure in BACKENDS:
        # 1. Exact 0.0 mm touching -> PASS
        out_touch = {
            "markers": [{"marker_id": 1, "spreads": [1]}],
            "placements": [
                {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "L1", "vertices": _transform(L_verts, 0, 0, 0)},
                {"marker_id": 1, "set_id": 2, "size": "S", "piece_id": "L1", "vertices": _transform(L_verts, 40, 0, 0)},
            ],
        }
        r = validate_cutting_plan(inp_basic, out_touch, force_pure_python=pure)
        assert r["valid"], f"Touching failed (pure={pure}): {r['errors']}"

        # 2. Grazing 0.005 mm overlap -> PASS at tol=0.01, FAIL at strict (tol=1e-6)
        out_graze = copy.deepcopy(out_touch)
        out_graze["placements"][1]["vertices"] = _transform(L_verts, 39.995, 0, 0)
        r_ok = validate_cutting_plan(inp_basic, out_graze, tol=0.01, force_pure_python=pure)
        assert r_ok["valid"], f"0.005mm graze should pass tol=0.01 (pure={pure}): {r_ok['errors']}"
        r_strict = validate_cutting_plan(inp_basic, out_graze, tol=1e-6, force_pure_python=pure)
        assert not r_strict["valid"] and len(r_strict["overlaps"]) == 1, f"0.005mm graze should fail strict (pure={pure})"

        # 3. Real 0.02 mm overlap -> FAIL
        out_ov = copy.deepcopy(out_touch)
        out_ov["placements"][1]["vertices"] = _transform(L_verts, 39.98, 0, 0)
        r_ov = validate_cutting_plan(inp_basic, out_ov, force_pure_python=pure)
        assert not r_ov["valid"] and len(r_ov["overlaps"]) == 1, f"0.02mm overlap missed (pure={pure})"

        # 4. Identical / 100% coincident polygons -> FAIL
        out_same = copy.deepcopy(out_touch)
        out_same["placements"][1]["vertices"] = _transform(L_verts, 0, 0, 0)
        r_same = validate_cutting_plan(inp_basic, out_same, force_pure_python=pure)
        assert not r_same["valid"] and len(r_same["overlaps"]) == 1, f"Coincident overlap missed (pure={pure})"

        # 5. Cross / scissor overlap (no vertex inside other polygon!) -> FAIL
        inp_cross = {
            "W": 200,
            "order": {"S": 1},
            "pieces": [
                {"id": "H", "size": "S", "quantity": 1, "vertices": bar_h},
                {"id": "V", "size": "S", "quantity": 1, "vertices": bar_v},
            ],
        }
        out_cross = {
            "markers": [{"marker_id": 1, "spreads": [1]}],
            "placements": [
                {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "H", "vertices": _transform(bar_h, 0, 45, 0)},
                {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "V", "vertices": _transform(bar_v, 45, 0, 0)},
            ],
        }
        r_cross = validate_cutting_plan(inp_cross, out_cross, force_pure_python=pure)
        assert not r_cross["valid"] and len(r_cross["overlaps"]) == 1, f"Cross overlap missed (pure={pure})"

        # 6. Sharp-tip needle poke (0.05 mm inside bar_v) -> FAIL
        inp_tip = {
            "W": 200,
            "order": {"S": 1},
            "pieces": [
                {"id": "N", "size": "S", "quantity": 1, "vertices": needle},
                {"id": "V", "size": "S", "quantity": 1, "vertices": bar_v},
            ],
        }
        out_tip = {
            "markers": [{"marker_id": 1, "spreads": [1]}],
            "placements": [
                {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "N", "vertices": _transform(needle, 0, 50, 0)},
                {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "V", "vertices": _transform(bar_v, 49.95, 0, 0)},
            ],
        }
        r_tip = validate_cutting_plan(inp_tip, out_tip, force_pure_python=pure)
        assert not r_tip["valid"] and len(r_tip["overlaps"]) == 1, f"Sharp-tip poke missed (pure={pure})"

        # 7. Collinear-edge shared smaller box inside bigger box -> FAIL
        inp_col = {
            "W": 200,
            "order": {"S": 1},
            "pieces": [
                {"id": "BIG", "size": "S", "quantity": 1, "vertices": [[0, 0], [50, 0], [50, 50], [0, 50]]},
                {"id": "SML", "size": "S", "quantity": 1, "vertices": [[0, 0], [20, 0], [20, 50], [0, 50]]},
            ],
        }
        out_col = {
            "markers": [{"marker_id": 1, "spreads": [1]}],
            "placements": [
                {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "BIG", "vertices": [[0, 0], [50, 0], [50, 50], [0, 50]]},
                {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "SML", "vertices": [[0, 0], [20, 0], [20, 50], [0, 50]]},
            ],
        }
        r_col = validate_cutting_plan(inp_col, out_col, force_pure_python=pure)
        assert not r_col["valid"] and len(r_col["overlaps"]) == 1, f"Collinear nested box missed (pure={pure})"

        # 8. Out of bounds: x < -tol, y < -tol, y > W + tol -> FAIL; within 0.005 mm -> PASS
        for dx, dy, expect_ok in [(-0.005, 0, True), (-0.02, 0, False), (0, -0.02, False), (0, 150.02, False), (0, 150.005, True)]:
            out_oob = {
                "markers": [{"marker_id": 1, "spreads": [2]}],
                "placements": [
                    {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "L1", "vertices": _transform(L_verts, dx, dy, 0)},
                ],
            }
            ro = validate_cutting_plan(inp_basic, out_oob, force_pure_python=pure)
            assert ro["valid"] == expect_ok, f"OOB test ({dx},{dy}) expected {expect_ok} got {ro['valid']} (pure={pure})"

        # 9. Mirroring, 90° rotation, cyclic vertex shift, reversed vertex order -> ALL FAIL
        mirrored = [[40 - x, y] for x, y in L_verts]
        rot90 = [[50 - y, x] for x, y in L_verts]
        shifted = L_verts[1:] + L_verts[:1]
        reversed_v = list(reversed(L_verts))
        for label, bad_v in [("mirror", mirrored), ("rot90", rot90), ("cyclic_shift", shifted), ("reversed", reversed_v)]:
            out_bad = {
                "markers": [{"marker_id": 1, "spreads": [2]}],
                "placements": [
                    {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "L1", "vertices": bad_v},
                ],
            }
            rb = validate_cutting_plan(inp_basic, out_bad, force_pure_python=pure)
            assert not rb["valid"], f"Transform {label} should have failed (pure={pure})"


def test_modes_locks_completeness_and_order() -> None:
    p1 = [[0, 0], [30, 0], [30, 20], [0, 20]]
    p2 = [[0, 0], [20, 0], [20, 25], [0, 25]]
    inp = {
        "W": 200,
        "order": {"S": 10},
        "pieces": [
            {"id": "A", "size": "S", "quantity": 1, "vertices": p1},
            {"id": "B", "size": "S", "quantity": 1, "vertices": p2},
        ],
    }
    # Mixed 0° (A) and 180° (B) inside the SAME set_id=1
    out_mixed = {
        "markers": [{"marker_id": 1, "spreads": [6, 4]}],  # 2 spreads = 10 plies
        "placements": [
            {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "A", "vertices": _transform(p1, 0, 0, 0)},
            {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "B", "vertices": _transform(p2, 50, 25, 180)},
        ],
    }
    r_free = validate_cutting_plan(inp, out_mixed, mode="free_180")
    assert r_free["valid"] and r_free["kpis"]["num_spreads"] == 2
    assert not validate_cutting_plan(inp, out_mixed, mode="set_one_way")["valid"]
    assert not validate_cutting_plan(inp, out_mixed, mode="all_one_way")["valid"]

    # Per-piece angle locks in free_180
    assert validate_cutting_plan(inp, out_mixed, mode="free_180", piece_angles={"A": 0, "S:B": 180})["valid"]
    assert not validate_cutting_plan(inp, out_mixed, mode="free_180", piece_angles={"S:B": 0})["valid"]
    assert not validate_cutting_plan(inp, out_mixed, mode="free_180", piece_angles={"A": 90})["valid"]

    # Missing piece in set -> fails + reports missing_pieces
    out_missing = {
        "markers": [{"marker_id": 1, "spreads": [10]}],
        "placements": [out_mixed["placements"][0]],
    }
    rm = validate_cutting_plan(inp, out_missing, mode="free_180")
    assert not rm["valid"]
    assert len(rm["missing_pieces"]) == 1
    assert rm["missing_pieces"][0]["piece_id"] == "B" and rm["missing_pieces"][0]["diff"] == -1

    # Single-marker mode skips order total check
    out_single = {
        "markers": [{"marker_id": 1, "spreads": [1]}],
        "placements": out_mixed["placements"],
    }
    assert not validate_cutting_plan(inp, out_single, check_order=True)["valid"]
    assert validate_cutting_plan(inp, out_single, check_order=False)["valid"]

    # Empty markers fails even in single-marker mode
    assert not validate_cutting_plan(inp, {"markers": [], "placements": []}, check_order=False)["valid"]


def test_all_11_official_datasets() -> None:
    files = sorted(glob.glob(os.path.join(DATASET_DIR, "*.json")))
    assert len(files) == 11, f"Expected 11 official datasets, found {len(files)}"

    shapely_results = []
    pure_results = []
    for path in files:
        name = os.path.basename(path)
        inp = json.loads(open(path, encoding="utf-8").read())
        out = _build_shelf_plan(inp, mode="set_one_way", max_plies=80)

        r_sh = validate_cutting_plan(inp, out, mode="set_one_way", max_plies=80, elapsed_sec=1.5, force_pure_python=False)
        assert r_sh["valid"], f"{name} shapely failed: {r_sh['errors'][:5]}"

        r_py = validate_cutting_plan(inp, out, mode="set_one_way", max_plies=80, elapsed_sec=1.5, force_pure_python=True)
        assert r_py["valid"], f"{name} pure_python failed: {r_py['errors'][:5]}"

        # Verify identical KPIs across both backends
        assert r_sh["kpis"] == r_py["kpis"], f"{name} KPI mismatch between backends"

        # Verify KPI identities
        k = r_sh["kpis"]
        sc = k["size_consumption_m_per_unit"]
        recon = sum(sc[sz] * inp["order"][sz] for sz in inp["order"] if inp["order"][sz] > 0)
        assert abs(recon - k["total_fabric_m"]) < 0.02, f"{name} size consumption mismatch: {recon} vs {k['total_fabric_m']}"
        expected_waste = k["total_fabric_m"] * (1.0 - k["overall_util_pct"] / 100.0)
        assert abs(expected_waste - k["waste_fabric_m"]) < 0.02, f"{name} waste mismatch"

        shapely_results.append(r_sh)
        pure_results.append(r_py)
        print(
            f"  [OK] {name:<24} W={inp['W']:<4} markers={k['num_markers']} spreads={k['num_spreads']:<2} "
            f"util={k['overall_util_pct']:5.2f}% fabric={k['total_fabric_m']:7.2f}m"
        )

    agg_sh = aggregate_multi_dataset(shapely_results)
    agg_py = aggregate_multi_dataset(pure_results)
    assert agg_sh == agg_py
    assert agg_sh["valid_datasets"] == 11 and agg_sh["invalid_datasets"] == 0
    print(f"  [AGG] {agg_sh}")


def test_cli_smoke() -> None:
    inp = {
        "W": 1500,
        "order": {"S": 60, "M": 30},
        "pieces": [
            {"id": "R1", "size": "S", "quantity": 1, "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
            {"id": "R1", "size": "M", "quantity": 1, "vertices": [[0, 0], [64, 0], [64, 84], [0, 84]]},
        ],
    }
    out_ok = {
        "markers": [{"marker_id": 1, "spreads": [30]}],
        "placements": [
            {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "R1", "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
            {"marker_id": 1, "set_id": 2, "size": "S", "piece_id": "R1", "vertices": [[120, 80], [60, 80], [60, 0], [120, 0]]},
            {"marker_id": 1, "set_id": 3, "size": "M", "piece_id": "R1", "vertices": [[120, 0], [184, 0], [184, 84], [120, 84]]},
        ],
    }
    validator_py = os.path.join(os.path.dirname(os.path.abspath(__file__)), "validator.py")
    with tempfile.TemporaryDirectory() as td:
        in_p = os.path.join(td, "in.json")
        out_p = os.path.join(td, "out.json")
        open(in_p, "w").write(json.dumps(inp))
        open(out_p, "w").write(json.dumps(out_ok))

        p_ok = subprocess.run(
            [sys.executable, validator_py, in_p, out_p, "--mode", "set_one_way"],
            capture_output=True, text=True, check=False,
        )
        assert p_ok.returncode == 0, f"CLI valid failed: {p_ok.stderr}"
        parsed = json.loads(p_ok.stdout)
        assert parsed["valid"] is True and parsed["backend"] == "shapely"

        p_bad = subprocess.run(
            [sys.executable, validator_py, in_p, out_p, "--mode", "all_one_way", "--pure-python"],
            capture_output=True, text=True, check=False,
        )
        assert p_bad.returncode == 1, f"CLI invalid should return 1, got {p_bad.returncode}"
        parsed_bad = json.loads(p_bad.stdout)
        assert parsed_bad["valid"] is False and parsed_bad["backend"] == "pure_python"


if __name__ == "__main__":
    test_official_example_1()
    print("[PASS] Official Example 1 (both backends)")
    test_official_example_2_ppj001()
    print("[PASS] Official Example 2 PPJ001 (both backends)")
    test_geometry_and_overlap_rules()
    print("[PASS] Geometry, 0.01mm tolerance, overlap & transform rules (both backends)")
    test_modes_locks_completeness_and_order()
    print("[PASS] Orientation modes, per-piece locks, completeness & order rules")
    test_all_11_official_datasets()
    print("[PASS] All 11 official Finals datasets (both backends + multi-dataset aggregation)")
    test_cli_smoke()
    print("[PASS] CLI smoke test (exit codes + JSON stdout)")
    print("ALL VALIDATOR TESTS PASSED!")
