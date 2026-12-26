"""End-to-end tests for min_gap_mm hyperparameter, piece_angles, set completeness,
safe renest, and full FastAPI backend endpoints."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.main import app
from backend.spade_engine import FINALS_NEST_BIN, clear_cache, nest_single_marker
from backend.validator import validate_marker_placements

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASET_228 = REPO_ROOT / "data" / "dataset-FinalHackathon-main" / "228.json"
DATASET_Z80252 = REPO_ROOT / "data" / "dataset-FinalHackathon-main" / "Z80252.json"

client = TestClient(app)


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def test_finals_nest_min_gap_thresholds() -> None:
    """Verify Rust finals-nest enforces min_gap_mm = 0, 1.0, 3.0 mm strictly."""
    assert FINALS_NEST_BIN.is_file()
    inp = _load_json(DATASET_Z80252)
    sizes = [s for s, q in inp["order"].items() if q > 0]
    ratio = {sizes[0]: 2}
    clear_cache()

    lengths = {}
    for gap in (0.0, 1.0, 3.0):
        res = nest_single_marker(
            inp=inp,
            ratio=ratio,
            direction_mode="free_180",
            quality="fast",
            time_limit_sec=1.2,
            threads=2,
            use_cache=False,
            min_gap_mm=gap,
        )
        pls = [
            {
                "marker_id": 1,
                "set_id": p["set_id"],
                "size": p["size"],
                "piece_id": p["piece_id"],
                "vertices": p["vertices"],
            }
            for p in res["placements"]
        ]
        val = validate_marker_placements(
            inp=inp,
            placements=pls,
            direction_mode="free_180",
            min_gap_mm=gap,
        )
        assert val["valid"], f"gap={gap} failed validation: {val['errors']}"
        assert len(val["overlaps"]) == 0
        assert len(val["clearance_violations"]) == 0
        if gap > 0.0:
            assert val["min_actual_gap_mm"] is not None
            assert val["min_actual_gap_mm"] >= gap - 0.01, (
                f"Expected actual gap >= {gap - 0.01}, got {val['min_actual_gap_mm']}"
            )
        lengths[gap] = val["marker_length_mm"]

    # Larger gap should generally require non-trivially valid separation (all valid verified above)
    assert lengths[3.0] > 0 and lengths[1.0] > 0 and lengths[0.0] > 0


def test_validator_detects_clearance_violation_and_incomplete_set() -> None:
    """Verify validator flags < threshold clearance (without overlap) and missing pieces."""
    inp = {
        "W": 500,
        "order": {"S": 2},
        "pieces": [
            {"id": "R1", "size": "S", "quantity": 1, "vertices": [[0, 0], [100, 0], [100, 100], [0, 100]]},
            {"id": "R2", "size": "S", "quantity": 1, "vertices": [[0, 0], [50, 0], [50, 50], [0, 50]]},
        ],
    }
    # Place R1 and R2 separated by 0.5 mm (non-overlapping, valid at gap=0, VIOLATION at gap=1.0!)
    pls_close = [
        {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "R1", "vertices": [[0, 0], [100, 0], [100, 100], [0, 100]]},
        {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "R2", "vertices": [[100.5, 0], [150.5, 0], [150.5, 50], [100.5, 50]]},
    ]
    val0 = validate_marker_placements(inp, pls_close, direction_mode="free_180", min_gap_mm=0.0)
    assert val0["valid"]
    assert abs((val0["min_actual_gap_mm"] or 0.0) - 0.5) < 1e-3

    val1 = validate_marker_placements(inp, pls_close, direction_mode="free_180", min_gap_mm=1.0)
    assert not val1["valid"]
    assert len(val1["overlaps"]) == 0
    assert len(val1["clearance_violations"]) == 1
    assert abs(val1["clearance_violations"][0]["distance_mm"] - 0.5) < 1e-3
    assert val1["clearance_violations"][0]["required_mm"] == 1.0

    # Place separated by 1.2 mm -> valid at gap=1.0!
    pls_ok = [
        {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "R1", "vertices": [[0, 0], [100, 0], [100, 100], [0, 100]]},
        {"marker_id": 1, "set_id": 1, "size": "S", "piece_id": "R2", "vertices": [[101.2, 0], [151.2, 0], [151.2, 50], [101.2, 50]]},
    ]
    val_ok = validate_marker_placements(inp, pls_ok, direction_mode="free_180", min_gap_mm=1.0)
    assert val_ok["valid"]
    assert len(val_ok["set_status"]) == 1
    assert val_ok["set_status"][0]["complete"] is True

    # Delete R2 -> incomplete_sets and set_status immediately report missing piece!
    val_missing = validate_marker_placements(inp, [pls_ok[0]], direction_mode="free_180", min_gap_mm=1.0)
    assert not val_missing["valid"]
    assert len(val_missing["incomplete_sets"]) == 1
    assert val_missing["set_status"][0]["complete"] is False
    assert any("R2" in m for m in val_missing["set_status"][0]["missing"])


def test_api_dataset_catalog_single_marker_piece_angles_and_renest() -> None:
    """Test full FastAPI flow: piece_catalog, single marker with piece_angles + min_gap_mm, renest, and bad-lock 422."""
    r = client.get("/api/datasets/Z80252.json")
    assert r.status_code == 200
    data = r.json()
    assert "piece_catalog" in data["summary"]
    catalog = data["summary"]["piece_catalog"]
    assert len(catalog) > 0
    first_pid = catalog[0]["id"]

    # Run Single Marker with per-piece angle lock = 180 and min_gap_mm = 1.5
    r_single = client.post(
        "/api/marker/single",
        json={
            "dataset_name": "Z80252.json",
            "mode": "user_input",
            "ratio": {data["summary"]["active_sizes"][0]: 2},
            "direction_mode": "free_180",
            "min_gap_mm": 1.5,
            "piece_angles": {first_pid: 180},
            "time_limit_sec": 1.2,
        },
    )
    assert r_single.status_code == 200, r_single.text
    sres = r_single.json()
    assert sres["validation"]["valid"], sres["validation"]["errors"]
    assert sres["min_gap_mm"] == 1.5
    assert sres["piece_angles"] == {first_pid: 180}
    assert sres["validation"]["min_actual_gap_mm"] >= 1.49
    for pl in sres["ui_placements"]:
        if pl["piece_id"] == first_pid:
            assert pl["angle_deg"] == 180

    # Lock first piece and renest unlocked pieces while preserving min_gap_mm=1.5 and piece_angles!
    locked_flags = [i == 0 for i in range(len(sres["ui_placements"]))]
    r_renest = client.post(
        "/api/marker/renest",
        json={
            "input": data["input"],
            "placements": sres["ui_placements"],
            "locked_flags": locked_flags,
            "direction_mode": "free_180",
            "min_gap_mm": 1.5,
            "piece_angles": {first_pid: 180},
            "time_limit_sec": 1.0,
        },
    )
    assert r_renest.status_code == 200, r_renest.text
    rn = r_renest.json()
    assert rn["validation"]["valid"], rn["validation"]["errors"]
    assert rn["validation"]["min_actual_gap_mm"] >= 1.49

    # Move locked piece far out of bounds and attempt renest -> must return 422, NOT wipe placements!
    bad_pls = json.loads(json.dumps(sres["ui_placements"]))
    bad_pls[0]["vertices"] = [[x - 5000.0, y - 5000.0] for x, y in bad_pls[0]["vertices"]]
    r_bad = client.post(
        "/api/marker/renest",
        json={
            "input": data["input"],
            "placements": bad_pls,
            "locked_flags": locked_flags,
            "direction_mode": "free_180",
            "min_gap_mm": 1.5,
            "time_limit_sec": 0.6,
        },
    )
    # Either cleanly rejected with 422 or flagged invalid without empty placements
    if r_bad.status_code == 200:
        assert len(r_bad.json()["placements"]) == len(bad_pls)
        assert not r_bad.json()["validation"]["valid"]
    else:
        assert r_bad.status_code == 422


def test_api_full_cutting_plan_with_min_gap_and_reports() -> None:
    """Test async /api/plan/run with min_gap_mm=1.0, piece_angles, and HTML/CSV report exports."""
    r = client.get("/api/datasets/Z80252.json")
    assert r.status_code == 200
    ds = r.json()
    first_pid = ds["summary"]["piece_catalog"][0]["id"]

    r_run = client.post(
        "/api/plan/run",
        json={
            "dataset_name": "Z80252.json",
            "direction_mode": "free_180",
            "min_gap_mm": 1.0,
            "piece_angles": {first_pid: 0},
            "fast_time_sec": 0.4,
            "polish_time_sec": 1.0,
        },
    )
    assert r_run.status_code == 202
    job_id = r_run.json()["job_id"]

    result = None
    for _ in range(120):
        st = client.get(f"/api/plan/status/{job_id}").json()
        if st["status"] == "completed":
            result = st["result"]
            break
        assert st["status"] != "failed", st["error"]
        time.sleep(0.25)
    assert result is not None, "Plan job timed out"
    assert len(result["plans"]) == 3
    assert result["applied_constraints"]["min_gap_mm"] == 1.0
    assert result["applied_constraints"]["piece_angles"] == {first_pid: 0}

    rec = next(p for p in result["plans"] if p["recommended"])
    assert rec["valid"], rec["errors"]
    assert rec["metrics"]["min_gap_mm"] == 1.0
    assert rec["metrics"]["min_actual_gap_mm"] >= 0.99
    for sz, chk in rec["order_check"].items():
        assert chk["diff"] == 0, f"Order mismatch on {sz}: {chk}"

    # Verify HTML & CSV reports include gap, piece angles, per-marker lengths, and order check
    r_html = client.post(
        "/api/export/report",
        json={
            "format": "html",
            "dataset_name": "Z80252.json",
            "input": ds["input"],
            "plan_result": result,
            "selected_plan": rec,
        },
    )
    assert r_html.status_code == 200
    assert "Khoảng cách giữa các giác" in r_html.text
    assert "Khớp 0" in r_html.text
    assert f"{first_pid}=0°" in r_html.text

    r_csv = client.post(
        "/api/export/report",
        json={
            "format": "csv",
            "dataset_name": "Z80252.json",
            "input": ds["input"],
            "plan_result": result,
            "selected_plan": rec,
        },
    )
    assert r_csv.status_code == 200
    assert "ĐỐI CHIẾU ĐƠN HÀNG" in r_csv.text
    assert "3. Chiều dài từng sơ đồ" in r_csv.text


def test_arbitrary_many_sizes_numeric_and_special_chars() -> None:
    """Verify backend, cache keys, Rust solver, validator, and reports handle 8 arbitrary
    sizes including numbers, slashes, ampersands, spaces, and plus/hash symbols."""
    from backend.validator import sort_sizes

    raw_sizes = ["100", "28", "32/30", "S&M", "3-4Y", "XL+", "Size #1", "30"]
    sorted_sz = sort_sizes(raw_sizes)
    assert sorted_sz.index("28") < sorted_sz.index("30") < sorted_sz.index("100")

    # Build a valid 8-size synthetic order with irregular polygons
    pieces = []
    order = {}
    for idx, sz in enumerate(raw_sizes):
        order[sz] = 15 + idx * 5
        w_p = 180.0 + idx * 12.0
        h_p = 240.0 + idx * 10.0
        pieces.append(
            {
                "id": "FRONT",
                "size": sz,
                "quantity": 1,
                "vertices": [[0, 0], [w_p, 0], [w_p - 15, h_p], [10, h_p]],
            }
        )
        pieces.append(
            {
                "id": "POCKET",
                "size": sz,
                "quantity": 2,
                "vertices": [[0, 0], [90, 0], [90, 110], [0, 110]],
            }
        )

    inp = {"W": 1500, "order": order, "pieces": pieces}

    # 1. Upload endpoint accepts special-char sizes cleanly
    r_up = client.post(
        "/api/upload",
        content=json.dumps(inp).encode("utf-8"),
        headers={"Content-Type": "application/json"},
    )
    assert r_up.status_code == 200, r_up.text
    summary = r_up.json()["summary"]
    assert len(summary["active_sizes"]) == 8

    # 2. Full Cutting Plan run across all 8 arbitrary sizes (verifies safe cache keys + MILP + Rust!)
    r_run = client.post(
        "/api/plan/run",
        json={
            "dataset_name": "custom_8sizes_special.json",
            "input": inp,
            "direction_mode": "free_180",
            "min_gap_mm": 1.0,
            "fast_time_sec": 0.35,
            "polish_time_sec": 0.8,
        },
    )
    assert r_run.status_code == 202, r_run.text
    job_id = r_run.json()["job_id"]

    result = None
    for _ in range(120):
        st = client.get(f"/api/plan/status/{job_id}").json()
        if st["status"] == "completed":
            result = st["result"]
            break
        assert st["status"] != "failed", st["error"]
        time.sleep(0.25)
    assert result is not None
    rec = next(p for p in result["plans"] if p["recommended"])
    assert rec["valid"], rec["errors"]
    assert rec["metrics"]["min_actual_gap_mm"] >= 0.99
    assert len(rec["order_check"]) == 8
    for sz, chk in rec["order_check"].items():
        assert chk["diff"] == 0, f"Order mismatch on size {sz!r}: {chk}"

    # 3. HTML report safely escapes special characters like S&M
    r_html = client.post(
        "/api/export/report",
        json={
            "format": "html",
            "dataset_name": "custom_8sizes_special.json",
            "input": inp,
            "plan_result": result,
            "selected_plan": rec,
        },
    )
    assert r_html.status_code == 200
    assert "S&amp;M" in r_html.text
    assert "32/30" in r_html.text

