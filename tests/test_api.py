"""Phase 4 API Integration Tests for Final Round FastAPI Backend."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from backend.main import app  # noqa: E402
from backend.validator import validate_cutting_plan  # noqa: E402

client = TestClient(app)


def test_health_datasets_and_team_config():
    r = client.get("/api/health")
    assert r.status_code == 200
    h = r.json()
    assert h["status"] == "ok"
    assert h["spade_binary_ready"] is True

    rd = client.get("/api/datasets")
    assert rd.status_code == 200
    ds = rd.json()
    assert ds["count"] >= 10
    assert any(d["name"] == "228.json" for d in ds["datasets"])

    r1 = client.get("/api/datasets/dev3-105-pcs.json")
    assert r1.status_code == 200
    assert r1.json()["summary"]["W"] == 1500.0


def test_upload_plan_run_exports_single_and_renest():
    sample_path = ROOT / "data" / "dataset-FinalHackathon-main" / "dev3-105-pcs.json"
    raw_bytes = sample_path.read_bytes()

    # 1. Upload endpoint
    ru = client.post("/api/upload", files={"file": ("dev3-105-pcs.json", raw_bytes, "application/json")})
    assert ru.status_code == 200, ru.text
    inp = ru.json()["input"]

    # 2. Async Plan Run + Poll
    rr = client.post(
        "/api/plan/run",
        json={
            "dataset_name": "dev3-105-pcs.json",
            "direction_mode": "free_180",
            "max_plies_per_spread": 40,
            "max_sets_per_marker": 6,
            "fast_time_sec": 0.35,
            "polish_time_sec": 0.8,
        },
    )
    assert rr.status_code == 202, rr.text
    job_id = rr.json()["job_id"]

    status_data = None
    for _ in range(120):
        rs = client.get(f"/api/plan/status/{job_id}")
        assert rs.status_code == 200
        status_data = rs.json()
        if status_data["status"] in ("completed", "failed"):
            break
        time.sleep(0.25)

    assert status_data is not None and status_data["status"] == "completed", status_data
    res = status_data["result"]
    assert len(res["plans"]) == 3
    assert all(p["valid"] for p in res["plans"])

    # 3. Export Official JSON & validate strictly
    rj = client.get(f"/api/plan/{job_id}/export/json")
    assert rj.status_code == 200
    official = rj.json()
    assert set(official.keys()) == {"markers", "placements"}
    chk = validate_cutting_plan(
        inp, official, direction_mode="free_180", max_plies_per_spread=40, max_sets_per_marker=6
    )
    assert chk["valid"] is True, chk["errors"]

    # 4. Export HTML Report & CSV Report
    rh = client.get(f"/api/plan/{job_id}/export/report", params={"format": "html"})
    assert rh.status_code == 200
    assert "<svg" in rh.text and "BÁO CÁO KẾ HOẠCH CẮT" in rh.text

    rc = client.get(f"/api/plan/{job_id}/export/report", params={"format": "csv"})
    assert rc.status_code == 200
    assert "BÁO CÁO KẾ HOẠCH CẮT" in rc.text

    # 5. Secondary Single-Marker (auto_suggest & user_input)
    rs_auto = client.post(
        "/api/marker/single",
        json={"dataset_name": "dev3-105-pcs.json", "mode": "auto_suggest", "direction_mode": "all_one_way", "time_limit_sec": 0.6},
    )
    assert rs_auto.status_code == 200, rs_auto.text
    assert rs_auto.json()["validation"]["valid"] is True

    rs_usr = client.post(
        "/api/marker/single",
        json={"dataset_name": "dev3-105-pcs.json", "mode": "user_input", "ratio": {"M": 2}, "direction_mode": "per_set_one_way", "time_limit_sec": 0.6},
    )
    assert rs_usr.status_code == 200, rs_usr.text
    single_data = rs_usr.json()
    assert single_data["validation"]["valid"] is True

    # 6. Manual Lock + Renest
    pls = single_data["ui_placements"]
    locked_flags = [i == 0 for i in range(len(pls))]
    rn = client.post(
        "/api/marker/renest",
        json={
            "dataset_name": "dev3-105-pcs.json",
            "placements": pls,
            "locked_flags": locked_flags,
            "direction_mode": "per_set_one_way",
            "time_limit_sec": 0.8,
        },
    )
    assert rn.status_code == 200, rn.text
    assert rn.json()["validation"]["valid"] is True
    assert rn.json()["placements"][0]["vertices"] == pls[0]["vertices"]

    # 7. Live Validate endpoint (incomplete set detection)
    rv = client.post(
        "/api/validate",
        json={
            "dataset_name": "dev3-105-pcs.json",
            "mode": "single_marker",
            "placements": pls[:-1],  # remove 1 piece!
            "direction_mode": "per_set_one_way",
        },
    )
    assert rv.status_code == 200
    assert rv.json()["valid"] is False
    assert len(rv.json()["incomplete_sets"]) == 1
