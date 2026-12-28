"""Automated unit tests for backend/validator.py (Phase 1 Gate Check).

Verifies:
- Positive tests: touching pieces (gap=0), exact 0° & 180° rotations, all 3 direction modes,
  all 8 mandatory metrics including proportional per-size fabric norm, multi-spread markers.
- Negative tests: overlap > 0.01 mm, boundary exceeded, mirror flip, arbitrary angle (90°),
  direction mode violations, incomplete set, order surplus/deficit, user limit violations.
"""

from __future__ import annotations

import copy
import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.validator import (  # noqa: E402
    validate_cutting_plan,
    validate_input_schema,
    validate_marker_placements,
)


def _sample_input():
    """Minimal 2-size fixture based on Final Round schema (R1 60x80 + R2 40x80)."""
    return {
        "W": 1500,
        "order": {"S": 200, "M": 100},
        "pieces": [
            # Size S: 1 rectangle 60x80 (area 4800) + 1 triangle (area 2400) -> A_S = 7200
            {"id": "R1", "size": "S", "quantity": 1, "vertices": [[0, 0], [60, 0], [60, 80], [0, 80]]},
            {"id": "T1", "size": "S", "quantity": 1, "vertices": [[0, 0], [60, 0], [0, 80]]},
            # Size M: 1 rectangle 100x80 (area 8000) -> A_M = 8000
            {"id": "R1", "size": "M", "quantity": 1, "vertices": [[0, 0], [100, 0], [100, 80], [0, 80]]},
        ],
    }


def _rot180(verts, tx, ty):
    return [[tx - x, ty - y] for x, y in verts]


def _trans(verts, tx, ty):
    return [[tx + x, ty + y] for x, y in verts]


def _valid_plan_all_one_way():
    """1 marker with 2 sets of S + 1 set of M, 2 spreads [80, 20] = 100 plies -> S=200, M=100.
    Pieces touch directly (gap = 0) along x!
    """
    inp = _sample_input()
    r1_s = inp["pieces"][0]["vertices"]
    t1_s = inp["pieces"][1]["vertices"]
    r1_m = inp["pieces"][2]["vertices"]

    out = {
        "markers": [{"marker_id": 1, "spreads": [80, 20]}],
        "placements": [
            # Set 1 (S): R1 at [0..60], T1 touching at [60..120]
            {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "R1", "vertices": _trans(r1_s, 0, 0)},
            {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "T1", "vertices": _trans(t1_s, 60, 0)},
            # Set 2 (S): R1 touching at [120..180], T1 touching at [180..240]
            {"marker_id": 1, "set_id": 2, "size": "S", "piece_id": "R1", "vertices": _trans(r1_s, 120, 0)},
            {"marker_id": 1, "set_id": 2, "size": "S", "piece_id": "T1", "vertices": _trans(t1_s, 180, 0)},
            # Set 3 (M): R1 touching at [240..340] -> L_m = 340 mm
            {"marker_id": 1, "set_id": 3, "size": "M", "piece_id": "R1", "vertices": _trans(r1_m, 240, 0)},
        ],
    }
    return inp, out


def test_valid_plan_and_exact_8_metrics():
    inp, out = _valid_plan_all_one_way()
    res = validate_cutting_plan(
        inp,
        out,
        direction_mode="all_one_way",
        max_plies_per_spread=80,
        max_sets_per_marker=3,
        max_table_length=340.0,
        runtime_seconds=12.0,
    )
    assert res["valid"] is True, res["errors"]
    m = res["metrics"]
    assert m["num_markers"] == 1
    assert m["num_spreads"] == 2
    assert m["marker_lengths_m"]["1"] == pytest.approx(0.34, abs=1e-6)
    # Total area in marker = 2 * 7200 + 8000 = 22400 mm^2; L*W = 340 * 1500 = 510000 mm^2
    expected_eff = (22400.0 / 510000.0) * 100.0
    assert m["overall_efficiency_pct"] == pytest.approx(expected_eff, abs=0.02)
    # Total fabric = 0.34 m * 100 plies = 34.0 m
    assert m["total_fabric_m"] == pytest.approx(34.0, abs=1e-4)
    # Avg norm = 34.0 / 300
    assert m["avg_norm_m_per_unit"] == pytest.approx(34.0 / 300.0, abs=1e-4)
    # Per-size norm: S share = 14400 / 22400 of 34.0 m / 200 units; M share = 8000 / 22400 of 34.0 m / 100 units
    expected_norm_s = (34.0 * (14400.0 / 22400.0)) / 200.0
    expected_norm_m = (34.0 * (8000.0 / 22400.0)) / 100.0
    assert m["per_size_norm_m_per_unit"]["S"] == pytest.approx(expected_norm_s, abs=1e-4)
    assert m["per_size_norm_m_per_unit"]["M"] == pytest.approx(expected_norm_m, abs=1e-4)
    # Waste fabric = 34.0 - (22400 * 100) / (1500 * 1000)
    expected_waste = 34.0 - (22400.0 * 100.0) / (1500.0 * 1000.0)
    assert m["waste_fabric_m"] == pytest.approx(expected_waste, abs=1e-4)
    assert m["runtime_minutes"] == pytest.approx(0.2, abs=1e-4)


def test_direction_modes_enforcement():
    inp, out = _valid_plan_all_one_way()
    r1_s = inp["pieces"][0]["vertices"]
    t1_s = inp["pieces"][1]["vertices"]

    # Rotate BOTH pieces of Set 2 by 180° (all pieces in Set 2 share 180°)
    out_per_set = copy.deepcopy(out)
    out_per_set["placements"][2]["vertices"] = _rot180(r1_s, 180, 80)  # stays in [120..180] x [0..80]
    out_per_set["placements"][3]["vertices"] = _rot180(t1_s, 240, 80)  # stays in [180..240] x [0..80]

    # Fails all_one_way, PASSES per_set_one_way and free_180
    assert validate_cutting_plan(inp, out_per_set, direction_mode="all_one_way")["valid"] is False
    assert validate_cutting_plan(inp, out_per_set, direction_mode="per_set_one_way")["valid"] is True
    assert validate_cutting_plan(inp, out_per_set, direction_mode="free_180")["valid"] is True

    # Rotate ONLY T1 of Set 2 by 180° (R1 stays 0°, T1 is 180°)
    out_free = copy.deepcopy(out)
    out_free["placements"][3]["vertices"] = _rot180(t1_s, 240, 80)
    assert validate_cutting_plan(inp, out_free, direction_mode="all_one_way")["valid"] is False
    assert validate_cutting_plan(inp, out_free, direction_mode="per_set_one_way")["valid"] is False
    assert validate_cutting_plan(inp, out_free, direction_mode="free_180")["valid"] is True


def test_negative_overlap_tolerance():
    inp, out = _valid_plan_all_one_way()
    r1_m = inp["pieces"][2]["vertices"]

    # Tiny numeric overlap 0.005 mm (<= eps=0.01 mm) MUST PASS
    out_ok = copy.deepcopy(out)
    out_ok["placements"][4]["vertices"] = _trans(r1_m, 239.995, 0)
    assert validate_cutting_plan(inp, out_ok)["valid"] is True

    # Overlap 0.05 mm (> eps=0.01 mm) MUST FAIL
    out_bad = copy.deepcopy(out)
    out_bad["placements"][4]["vertices"] = _trans(r1_m, 239.95, 0)
    res_bad = validate_cutting_plan(inp, out_bad)
    assert res_bad["valid"] is False
    assert any("Chồng lấn" in e for e in res_bad["errors"])


def test_negative_mirror_angle_bounds_completeness_order_limits():
    inp, out = _valid_plan_all_one_way()

    # 1. Mirror flip (reversed x on asymmetric triangle T1) -> FAIL
    o_flip = copy.deepcopy(out)
    o_flip["placements"][1]["vertices"] = [[120, 0], [60, 0], [120, 80]]
    assert validate_cutting_plan(inp, o_flip)["valid"] is False

    # 2. 90° rotation -> FAIL
    o_rot90 = copy.deepcopy(out)
    o_rot90["placements"][4]["vertices"] = [[240, 0], [240, 100], [160, 100], [160, 0]]
    assert validate_cutting_plan(inp, o_rot90)["valid"] is False

    # 3. Outside fabric y > W + 0.01 -> FAIL
    o_oob = copy.deepcopy(out)
    o_oob["placements"][4]["vertices"] = _trans(inp["pieces"][2]["vertices"], 240, 1420.05)
    assert validate_cutting_plan(inp, o_oob)["valid"] is False

    # 4. Missing piece (incomplete set) -> FAIL
    o_inc = copy.deepcopy(out)
    o_inc["placements"].pop(1)
    r_inc = validate_cutting_plan(inp, o_inc)
    assert r_inc["valid"] is False
    assert any("không đủ chi tiết" in e for e in r_inc["errors"])

    # 5. Order mismatch (spreads [80, 21] = 101 plies -> surplus) -> FAIL
    o_ord = copy.deepcopy(out)
    o_ord["markers"][0]["spreads"] = [80, 21]
    r_ord = validate_cutting_plan(inp, o_ord)
    assert r_ord["valid"] is False
    assert any("Sai khớp đơn hàng" in e for e in r_ord["errors"])

    # 6. Exceeded user limits -> FAIL
    assert validate_cutting_plan(inp, out, max_plies_per_spread=79)["valid"] is False
    assert validate_cutting_plan(inp, out, max_sets_per_marker=2)["valid"] is False
    assert validate_cutting_plan(inp, out, max_table_length=339.0)["valid"] is False


def test_all_final_datasets_pass_input_schema():
    data_dir = ROOT / "data" / "dataset-FinalHackathon-main"
    files = sorted(data_dir.glob("*.json"))
    assert len(files) >= 10
    import json

    for f in files:
        inp = json.loads(f.read_text(encoding="utf-8"))
        errs = validate_input_schema(inp)
        assert errs == [], f"{f.name} failed schema: {errs}"
