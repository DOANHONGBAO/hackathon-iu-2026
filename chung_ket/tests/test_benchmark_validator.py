"""Unit tests for the independent strict validator (`benchmarks/validator.py`) and scenario generator."""

from __future__ import annotations

import ast
import copy
from pathlib import Path

from benchmarks.scenarios import (
    discover_datasets,
    generate_official_3mode_matrix,
    generate_scenarios,
)
from benchmarks.validator import EPS, validate_solution


def _make_sample_input() -> dict:
    # Asymmetric L-shape (so 0°, 180°, 90°, flip-X, flip-Y are all geometrically distinct!)
    l_shape = [[0.0, 0.0], [100.0, 0.0], [100.0, 40.0], [40.0, 40.0], [40.0, 100.0], [0.0, 100.0]]
    # Small 40x40 square
    sq = [[0.0, 0.0], [40.0, 0.0], [40.0, 40.0], [0.0, 40.0]]
    return {
        "W": 200.0,
        "order": {"S": 20, "M": 10},
        "pieces": [
            {"id": "BODY", "size": "S", "quantity": 1, "vertices": l_shape},
            {"id": "PKT", "size": "S", "quantity": 1, "vertices": sq},
            {"id": "BODY", "size": "M", "quantity": 1, "vertices": l_shape},
        ],
    }


def _shift(pts: list[list[float]], tx: float, ty: float) -> list[list[float]]:
    return [[x + tx, y + ty] for x, y in pts]


def _rot180(pts: list[list[float]], tx: float, ty: float) -> list[list[float]]:
    return [[tx - x, ty - y] for x, y in pts]


def _make_valid_output() -> dict:
    inp = _make_sample_input()
    l_shape = inp["pieces"][0]["vertices"]
    sq = inp["pieces"][1]["vertices"]
    # Marker 1: 2 sets of S + 1 set of M, spread [10] => S=20, M=10 (exact match!)
    # Set 1 (S, 0°): BODY at (0, 0), PKT touching flush inside notch at (40, 40) -> [40..80, 40..80]
    # Set 2 (S, 180°): BODY rotated 180° shifted to (200, 100) -> x=[100..200], y=[0..100],
    #                  PKT rotated 180° shifted to (160, 60) -> x=[120..160], y=[20..60]
    # Set 3 (M, 0°): BODY at (0, 100) -> x=[0..100], y=[100..200] (touches y=100 & y=200!)
    return {
        "markers": [{"marker_id": 1, "spreads": [10]}],
        "placements": [
            {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "BODY", "vertices": _shift(l_shape, 0.0, 0.0)},
            {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "PKT", "vertices": _shift(sq, 40.0, 40.0)},
            {"marker_id": 1, "set_id": 2, "size": "S", "piece_id": "BODY", "vertices": _rot180(l_shape, 200.0, 100.0)},
            {"marker_id": 1, "set_id": 2, "size": "S", "piece_id": "PKT", "vertices": _rot180(sq, 160.0, 60.0)},
            {"marker_id": 1, "set_id": 3, "size": "M", "piece_id": "BODY", "vertices": _shift(l_shape, 0.0, 100.0)},
        ],
    }


def test_validator_has_zero_backend_imports() -> None:
    """Guarantee benchmarks/validator.py is 100% independent of solver/backend code."""
    src = Path("benchmarks/validator.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith("backend")
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith("backend")


def test_valid_touching_and_exact_metrics() -> None:
    inp = _make_sample_input()
    out = _make_valid_output()
    # Valid in per_set_one_way and free_180 (set 1 is all 0°, set 2 is all 180°, set 3 is all 0°)
    rep = validate_solution(
        inp,
        out,
        orientation_mode="per_set_one_way",
        max_plies=10,
        max_sets_per_marker=3,
        max_table_length=200.0,
        runtime_seconds=1.5,
    )
    assert rep.valid, rep.errors
    assert rep.status == "PASS"

    # Exact metric check:
    # L-shape area = 100*40 + 40*60 = 6400 mm^2; PKT area = 1600 mm^2
    # Marker piece area = 2*(6400+1600) + 1*6400 = 22400 mm^2
    # Marker rect area = 200 * 200 = 40000 mm^2 => eff = 22400/40000 = 56.0%
    # Total fabric = 0.2m * 10 = 2.0 m
    assert abs(rep.metrics["overall_efficiency_pct"] - 56.0) < 1e-4
    assert abs(rep.metrics["total_fabric_m"] - 2.0) < 1e-6
    assert rep.metrics["num_markers"] == 1
    assert rep.metrics["num_spreads"] == 1
    # Per-size norm: S gets 2.0 * (16000/22400) / 20, M gets 2.0 * (6400/22400) / 10
    assert abs(rep.metrics["per_size_norm_m_per_unit"]["S"] - (2.0 * 16000 / 22400 / 20)) < 1e-4
    assert abs(rep.metrics["per_size_norm_m_per_unit"]["M"] - (2.0 * 6400 / 22400 / 10)) < 1e-4


def test_overlap_tolerance_vs_violation() -> None:
    inp = _make_sample_input()
    # Overlap by 0.006 mm (<= 0.01 mm) -> allowed
    out_tiny = _make_valid_output()
    out_tiny["placements"][1]["vertices"] = _shift(inp["pieces"][1]["vertices"], 39.994, 40.0)
    rep_ok = validate_solution(inp, out_tiny, orientation_mode="free_180")
    assert rep_ok.valid, rep_ok.errors

    # Overlap by 0.05 mm (> 0.01 mm) -> MUST FAIL
    out_bad = _make_valid_output()
    out_bad["placements"][1]["vertices"] = _shift(inp["pieces"][1]["vertices"], 39.95, 40.0)
    rep_bad = validate_solution(inp, out_bad, orientation_mode="free_180")
    assert not rep_bad.valid
    assert len(rep_bad.overlap_violations) >= 1


def test_no_flip_no_90deg_and_vertex_order() -> None:
    inp = _make_sample_input()
    l_shape = inp["pieces"][0]["vertices"]

    # Mirror flip X: (-x + 100, y) -> MUST FAIL
    out_flip = _make_valid_output()
    out_flip["placements"][4]["vertices"] = [[100.0 - x, y + 100.0] for x, y in l_shape]
    rep_flip = validate_solution(inp, out_flip, orientation_mode="free_180")
    assert not rep_flip.valid
    assert any("lật" in e.lower() for e in rep_flip.errors)

    # 90° rotation -> MUST FAIL
    out_90 = _make_valid_output()
    out_90["placements"][4]["vertices"] = [[100.0 - y, x + 100.0] for x, y in l_shape]
    rep_90 = validate_solution(inp, out_90, orientation_mode="free_180")
    assert not rep_90.valid

    # Reversed vertex order -> MUST FAIL
    out_rev = _make_valid_output()
    out_rev["placements"][4]["vertices"] = list(reversed(out_rev["placements"][4]["vertices"]))
    rep_rev = validate_solution(inp, out_rev, orientation_mode="free_180")
    assert not rep_rev.valid


def test_orientation_modes_strict() -> None:
    inp = _make_sample_input()
    out = _make_valid_output()

    # Set 2 is 180° -> MUST FAIL in all_one_way
    rep_a = validate_solution(inp, out, orientation_mode="all_one_way")
    assert not rep_a.valid
    assert any("all_one_way" in e for e in rep_a.errors)

    # Mix 0° BODY + 180° PKT in set 1 -> FAIL in per_set_one_way, PASS in free_180
    out_mix = copy.deepcopy(out)
    sq = inp["pieces"][1]["vertices"]
    out_mix["placements"][1]["vertices"] = _rot180(sq, 80.0, 80.0)  # same [40..80, 40..80] box, 180°
    rep_ps = validate_solution(inp, out_mix, orientation_mode="per_set_one_way")
    assert not rep_ps.valid
    assert any("per_set_one_way" in e for e in rep_ps.errors)
    rep_free = validate_solution(inp, out_mix, orientation_mode="free_180")
    assert rep_free.valid, rep_free.errors


def test_hard_limits_bounds_completeness_and_order() -> None:
    inp = _make_sample_input()
    out = _make_valid_output()

    # Exceed max_plies
    assert not validate_solution(inp, out, orientation_mode="free_180", max_plies=9).valid
    # Exceed max_sets_per_marker
    assert not validate_solution(inp, out, orientation_mode="free_180", max_sets_per_marker=2).valid
    # Exceed max_table_length
    assert not validate_solution(inp, out, orientation_mode="free_180", max_table_length=199.5).valid
    # Out of fabric Y > W + EPS
    out_oob = copy.deepcopy(out)
    out_oob["placements"][4]["vertices"] = _shift(inp["pieces"][0]["vertices"], 0.0, 100.05)
    assert not validate_solution(inp, out_oob, orientation_mode="free_180").valid
    # Missing piece in set 1
    out_miss = copy.deepcopy(out)
    out_miss["placements"].pop(1)
    assert not validate_solution(inp, out_miss, orientation_mode="free_180").valid
    # Order mismatch (spreads=[9] => S=18 != 20)
    out_ord = copy.deepcopy(out)
    out_ord["markers"][0]["spreads"] = [9]
    assert not validate_solution(inp, out_ord, orientation_mode="free_180").valid

    # Strict official PDF JSON format: stray extra keys MUST FAIL
    out_extra_root = copy.deepcopy(out)
    out_extra_root["extra"] = 1
    assert not validate_solution(inp, out_extra_root, orientation_mode="free_180").valid
    out_extra_pl = copy.deepcopy(out)
    out_extra_pl["placements"][0]["angle_deg"] = 0
    assert not validate_solution(inp, out_extra_pl, orientation_mode="free_180").valid


def test_dynamic_scenario_generator() -> None:
    profiles_quick = discover_datasets(mode="quick")
    assert len(profiles_quick) == 3
    sc_quick = generate_scenarios(profiles_quick, mode="quick")
    # Suite A: 3 datasets * 3 modes = 9
    assert sum(1 for s in sc_quick if s.suite == "A_baseline") == 9
    # Suite B: exact 2^3 = 8 combinations
    b_cases = [s for s in sc_quick if s.suite == "B_override"]
    assert len(b_cases) == 8
    bit_sigs = {
        (s.max_plies is not None, s.max_sets_per_marker is not None, s.max_table_length is not None)
        for s in b_cases
    }
    assert len(bit_sigs) == 8
    # Suite C: sweeps + combined tight present
    c_subs = {s.sub_suite for s in sc_quick if s.suite == "C_stress"}
    assert c_subs == {"sweep_table_len", "sweep_plies", "sweep_sets", "combined_tight"}

    # Full mode across all 10 production datasets (exclude_dev=True)
    profiles_10 = discover_datasets(mode="full", exclude_dev=True)
    assert len(profiles_10) == 10
    sc_full = generate_scenarios(profiles_10, mode="full")
    assert sum(1 for s in sc_full if s.suite == "A_baseline") == 30
    assert sum(1 for s in sc_full if s.suite == "B_override") == 80
    assert sum(1 for s in sc_full if s.suite == "C_stress") == 10 * (4 + 5 + 6 + 3)

    # Tight Official 3-mode matrix: 10 datasets * 6 profiles * 3 orientation modes = 180 cases
    sc_off = generate_official_3mode_matrix(profiles_10)
    assert len(sc_off) == 180
    tags = {s.config_tag for s in sc_off}
    assert tags == {
        "P0_auto_none",
        "P1_table_6000",
        "P2_table_3000",
        "P3_tight_10_2_3000",
        "P4_ultra_10_1_3000",
        "P5_tight_10_2_6000",
    }
