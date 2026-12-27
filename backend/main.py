"""Single-Port FastAPI Backend for IT Hackathon 2026 Final Round.

Serves:
- All REST API endpoints under /api/*
- Built React frontend SPA from frontend/dist at / on port 8000
  (ready for `cloudflared tunnel --url http://localhost:8000` with zero CORS issues)
"""

from __future__ import annotations

import asyncio
import json
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles

from backend.planner import run_cut_order_plan, run_single_marker
from backend.report_gen import generate_report_csv, generate_report_html
from backend.spade_engine import (
    FINALS_NEST_BIN,
    SPADE_STRIP_BIN,
    get_active_engine_name,
    get_cluster_workers,
    get_cpu_count,
    get_orchestrator_client,
    get_orchestrator_status,
    get_orchestrator_url,
    renest_with_locked,
)
from backend.validator import (
    DIRECTION_LABELS_VI,
    VALID_DIRECTION_MODES,
    summarize_input,
    validate_cutting_plan,
    validate_input_schema,
    validate_marker_placements,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
DATASETS_DIR = REPO_ROOT / "data" / "dataset-FinalHackathon-main"
FALLBACK_DATA_DIR = REPO_ROOT / "data"
FRONTEND_DIST = REPO_ROOT / "frontend" / "dist"
TEAM_CONFIG_PATH = Path(__file__).resolve().parent / "team_config.json"


def _active_datasets_dir() -> Path:
    if DATASETS_DIR.is_dir() and any(DATASETS_DIR.glob("*.json")):
        return DATASETS_DIR
    return FALLBACK_DATA_DIR

MAX_UPLOAD_BYTES = 15 * 1024 * 1024  # 15 MB
MAX_STORED_JOBS = 25

app = FastAPI(
    title="SPaDe Cutting Plan Studio — IT Hackathon 2026 Final Round",
    version="2.0.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

# Thread-safe in-memory async job store (keeps Cloudflare Tunnel from ever timing out)
_JOBS_LOCK = threading.RLock()
_JOBS: dict[str, dict[str, Any]] = {}
_JOB_ORDER: list[str] = []


def _load_team_config() -> dict[str, Any]:
    if TEAM_CONFIG_PATH.is_file():
        try:
            return json.loads(TEAM_CONFIG_PATH.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "team_name": "UIT.BTTN.SPaDe",
        "competition": "IT Hackathon 2026 — Vòng Chung kết",
        "members": [],
    }


def _load_dataset_by_name(name: str) -> tuple[str, dict[str, Any]]:
    clean = Path(name).name
    if not clean.endswith(".json"):
        clean += ".json"
    active_dir = _active_datasets_dir().resolve()
    path = (active_dir / clean).resolve()
    if not str(path).startswith(str(active_dir)) or not path.is_file():
        raise HTTPException(status_code=404, detail=f"Không tìm thấy bộ dữ liệu '{name}'.")
    return clean, json.loads(path.read_text(encoding="utf-8"))


def _resolve_input_from_body(body: dict[str, Any]) -> tuple[str, dict[str, Any]]:
    if body.get("input") is not None:
        inp = body["input"]
        errs = validate_input_schema(inp)
        if errs:
            raise HTTPException(status_code=422, detail={"message": "Dữ liệu đầu vào không hợp lệ.", "errors": errs})
        return str(body.get("dataset_name") or "custom_upload.json"), inp
    if body.get("dataset_name"):
        return _load_dataset_by_name(str(body["dataset_name"]))
    raise HTTPException(status_code=400, detail="Cần truyền 'dataset_name' hoặc 'input'.")


def _prune_old_jobs() -> None:
    while len(_JOB_ORDER) > MAX_STORED_JOBS:
        oldest = _JOB_ORDER[0]
        if _JOBS.get(oldest, {}).get("status") == "running":
            break
        _JOB_ORDER.pop(0)
        _JOBS.pop(oldest, None)


# ---------------------------------------------------------------------------
# Health & Team Info
# ---------------------------------------------------------------------------

@app.get("/api/health")
def api_health() -> dict[str, Any]:
    with _JOBS_LOCK:
        running_jobs = sum(1 for j in _JOBS.values() if j.get("status") == "running")
    orch_status = get_orchestrator_status()
    return {
        "status": "ok",
        "version": "2.2.0-orchestrated",
        "cpu_count": get_cpu_count(),
        "spade_binary_ready": SPADE_STRIP_BIN.is_file(),
        "finals_nest_ready": FINALS_NEST_BIN.is_file(),
        "engine": get_active_engine_name(),
        "cluster_workers": get_cluster_workers(),
        "orchestrator_url": get_orchestrator_url(),
        "orchestrator": orch_status,
        "running_jobs": running_jobs,
        "direction_modes": DIRECTION_LABELS_VI,
        "team": _load_team_config(),
    }


@app.get("/api/cluster/status")
def api_cluster_status() -> dict[str, Any]:
    st = get_orchestrator_status()
    if st is None:
        return {
            "ok": False,
            "connected": False,
            "orchestrator_url": get_orchestrator_url(),
            "message": "Orchestrator chưa bật — đang chạy chế độ local fallback.",
        }
    return {"connected": True, **st}


@app.get("/api/team-config")
def api_get_team_config() -> dict[str, Any]:
    return _load_team_config()


@app.put("/api/team-config")
async def api_update_team_config(request: Request) -> dict[str, Any]:
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Team config phải là JSON object.")
    cfg = {
        "team_name": str(body.get("team_name") or "UIT.BTTN.SPaDe"),
        "competition": str(body.get("competition") or "IT Hackathon 2026 — Vòng Chung kết"),
        "members": body.get("members") if isinstance(body.get("members"), list) else [],
    }
    TEAM_CONFIG_PATH.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    return cfg


# ---------------------------------------------------------------------------
# Datasets & Upload
# ---------------------------------------------------------------------------

@app.get("/api/datasets")
def api_list_datasets() -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    active_dir = _active_datasets_dir()
    if active_dir.is_dir():
        for p in sorted(active_dir.glob("*.json")):
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                summary = summarize_input(data)
                items.append(
                    {
                        "name": p.name,
                        "W": summary["W"],
                        "order": summary["order"],
                        "active_sizes": summary["active_sizes"],
                        "total_order": summary["total_order"],
                        "total_piece_definitions": summary["total_piece_definitions"],
                    }
                )
            except Exception:
                continue
    return {"datasets": items, "count": len(items)}


@app.get("/api/datasets/{name}")
def api_get_dataset(name: str) -> dict[str, Any]:
    clean, data = _load_dataset_by_name(name)
    return {
        "name": clean,
        "input": data,
        "summary": summarize_input(data),
    }


@app.post("/api/upload")
async def api_upload(request: Request) -> dict[str, Any]:
    ct = (request.headers.get("content-type") or "").lower()
    filename = "uploaded.json"

    if "multipart/form-data" in ct:
        form = await request.form()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            raise HTTPException(status_code=400, detail="Thiếu file tải lên.")
        raw = await upload.read()
        filename = getattr(upload, "filename", None) or "uploaded.json"
    else:
        raw = await request.body()

    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="File JSON vượt quá giới hạn 15 MB.")
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"File không phải JSON hợp lệ: {exc}")

    errs = validate_input_schema(data)
    if errs:
        raise HTTPException(status_code=422, detail={"message": "File JSON không đúng định dạng Vòng Chung kết.", "errors": errs})

    return {
        "name": filename,
        "input": data,
        "summary": summarize_input(data),
    }


# ---------------------------------------------------------------------------
# Asynchronous Cut Order Planning (Main Feature)
# ---------------------------------------------------------------------------

def _parse_optional_int(v: Any, name: str) -> int | None:
    if v is None or v == "":
        return None
    try:
        iv = int(v)
        if iv < 1:
            raise ValueError
        return iv
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail=f"'{name}' phải là số nguyên dương (>= 1).")


def _parse_optional_float(v: Any, name: str) -> float | None:
    if v is None or v == "":
        return None
    try:
        fv = float(v)
        if fv <= 0:
            raise ValueError
        return fv
    except (TypeError, ValueError):
        raise HTTPException(status_code=422, detail=f"'{name}' phải là số dương (> 0).")


def _parse_nonneg_float(v: Any, name: str, max_val: float = 50.0) -> float:
    if v is None or v == "":
        return 0.0
    try:
        fv = float(v)
        if not (0.0 <= fv <= max_val):
            raise ValueError
        return fv
    except (TypeError, ValueError):
        raise HTTPException(
            status_code=422,
            detail=f"'{name}' phải là số không âm trong khoảng [0, {max_val:g}] mm.",
        )


@app.post("/api/plan/run")
async def api_plan_run(request: Request) -> JSONResponse:
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Body phải là JSON object.")

    dataset_name, inp = _resolve_input_from_body(body)
    direction_mode = str(body.get("direction_mode") or "free_180")
    if direction_mode not in VALID_DIRECTION_MODES:
        raise HTTPException(status_code=422, detail=f"Chế độ chiều hướng không hợp lệ: {direction_mode}")

    max_plies = _parse_optional_int(body.get("max_plies_per_spread"), "max_plies_per_spread")
    max_sets = _parse_optional_int(body.get("max_sets_per_marker"), "max_sets_per_marker")
    max_table_len = _parse_optional_float(body.get("max_table_length"), "max_table_length")
    min_gap_mm = _parse_nonneg_float(body.get("min_gap_mm"), "min_gap_mm")
    raw_max_time = body.get("max_time_sec") if body.get("max_time_sec") is not None else body.get("time_budget_sec")
    max_time_sec = _parse_optional_float(raw_max_time, "max_time_sec")
    if max_time_sec is not None:
        if not (10.0 <= max_time_sec <= 3600.0):
            raise HTTPException(status_code=422, detail="'max_time_sec' phải nằm trong khoảng [10, 3600] giây.")
    piece_angles = body.get("piece_angles") if isinstance(body.get("piece_angles"), dict) else None
    fast_sec = float(body.get("fast_time_sec") or 0.85)
    polish_sec = float(body.get("polish_time_sec") or 3.0)

    job_id = f"plan_{int(time.time())}_{uuid.uuid4().hex[:6]}"
    stop_ev = threading.Event()
    job_rec: dict[str, Any] = {
        "job_id": job_id,
        "status": "running",
        "phase": "phase_a",
        "percent": 5,
        "message": "Đang khởi tạo bộ lập kế hoạch cắt...",
        "dataset_name": dataset_name,
        "direction_mode": direction_mode,
        "started_at": time.time(),
        "started_mono": time.monotonic(),
        "finished_at": None,
        "finished_mono": None,
        "input": inp,
        "result": None,
        "live_best": None,
        "stop_event": stop_ev,
        "stopping": False,
        "error": None,
    }
    with _JOBS_LOCK:
        _JOBS[job_id] = job_rec
        _JOB_ORDER.append(job_id)
        _prune_old_jobs()

    def _worker() -> None:
        def _progress(phase: str, pct: int, msg: str) -> None:
            with _JOBS_LOCK:
                job_rec["phase"] = phase
                job_rec["percent"] = pct
                job_rec["message"] = msg

        def _live(snap: dict[str, Any]) -> None:
            with _JOBS_LOCK:
                job_rec["live_best"] = snap

        try:
            res = run_cut_order_plan(
                inp=inp,
                direction_mode=direction_mode,
                max_plies_per_spread=max_plies,
                max_sets_per_marker=max_sets,
                max_table_length=max_table_len,
                fast_time_sec=fast_sec,
                polish_time_sec=polish_sec,
                piece_angles=piece_angles,
                min_gap_mm=min_gap_mm,
                progress_cb=_progress,
                live_cb=_live,
                stop_event=stop_ev,
                time_budget_sec=max_time_sec,
                use_cache=False,
                run_id=job_id,
            )
            with _JOBS_LOCK:
                job_rec["status"] = "completed"
                job_rec["phase"] = "done"
                job_rec["percent"] = 100
                job_rec["result"] = res
                job_rec["finished_at"] = time.time()
                job_rec["finished_mono"] = time.monotonic()
        except Exception as exc:
            with _JOBS_LOCK:
                job_rec["status"] = "failed"
                job_rec["error"] = str(exc)
                job_rec["message"] = f"Lỗi: {exc}"
                job_rec["finished_at"] = time.time()
                job_rec["finished_mono"] = time.monotonic()

    threading.Thread(target=_worker, name=f"worker-{job_id}", daemon=True).start()
    return JSONResponse(status_code=202, content={"job_id": job_id, "status": "running"})


@app.post("/api/plan/stop/{job_id}")
def api_plan_stop(job_id: str) -> dict[str, Any]:
    should_cancel = False
    with _JOBS_LOCK:
        rec = _JOBS.get(job_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy tác vụ '{job_id}'.")
        ev = rec.get("stop_event")
        if ev is not None and rec["status"] == "running":
            ev.set()
            rec["stopping"] = True
            rec["message"] = "Đang dừng sớm và chốt 3 phương án tốt nhất hiện có..."
            should_cancel = True
        status_now = rec["status"]
    if should_cancel:
        # Immediately fire best-effort cooperative cancel to Orchestrator (<= 0.45s)
        orch = get_orchestrator_client()
        if orch is not None:
            threading.Thread(
                target=orch.cancel_run,
                args=(job_id, 0.45),
                name=f"cancel-{job_id}",
                daemon=True,
            ).start()
    return {"job_id": job_id, "stopping": True, "status": status_now}


@app.get("/api/plan/status/{job_id}")
def api_plan_status(job_id: str) -> dict[str, Any]:
    with _JOBS_LOCK:
        rec = _JOBS.get(job_id)
        if rec is None:
            raise HTTPException(status_code=404, detail=f"Không tìm thấy tác vụ '{job_id}'.")
        end_m = rec.get("finished_mono") or time.monotonic()
        start_m = rec.get("started_mono") or end_m
        elapsed = max(0.0, end_m - start_m)
        return {
            "job_id": rec["job_id"],
            "status": rec["status"],
            "phase": rec["phase"],
            "percent": rec["percent"],
            "message": rec["message"],
            "dataset_name": rec["dataset_name"],
            "elapsed_sec": round(elapsed, 2),
            "stopping": bool(rec.get("stopping", False)),
            "live_best": rec.get("live_best"),
            "error": rec["error"],
            "result": rec["result"],
        }


# ---------------------------------------------------------------------------
# Secondary Feature: Single-Marker Nesting (Section 1.3)
# ---------------------------------------------------------------------------

@app.post("/api/marker/single")
async def api_marker_single(request: Request) -> dict[str, Any]:
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Body phải là JSON object.")

    dataset_name, inp = _resolve_input_from_body(body)
    mode = str(body.get("mode") or "user_input")
    if mode not in ("user_input", "auto_suggest"):
        raise HTTPException(status_code=422, detail="mode phải là 'user_input' hoặc 'auto_suggest'.")
    direction_mode = str(body.get("direction_mode") or "free_180")
    if direction_mode not in VALID_DIRECTION_MODES:
        raise HTTPException(status_code=422, detail=f"Chế độ chiều hướng không hợp lệ: {direction_mode}")

    ratio = body.get("ratio")
    max_sets = _parse_optional_int(body.get("max_sets_per_marker"), "max_sets_per_marker")
    max_table_len = _parse_optional_float(body.get("max_table_length"), "max_table_length")
    min_gap_mm = _parse_nonneg_float(body.get("min_gap_mm"), "min_gap_mm")
    piece_angles = body.get("piece_angles") if isinstance(body.get("piece_angles"), dict) else None
    raw_t = body.get("max_time_sec") if body.get("max_time_sec") is not None else body.get("time_limit_sec")
    time_limit = float(raw_t) if (raw_t is not None and raw_t != "") else 15.0

    try:
        res = await asyncio.to_thread(
            run_single_marker,
            inp=inp,
            mode=mode,
            ratio=ratio,
            direction_mode=direction_mode,
            max_sets_per_marker=max_sets,
            max_table_length=max_table_len,
            time_limit_sec=min(max(0.5, time_limit), 300.0),
            piece_angles=piece_angles,
            min_gap_mm=min_gap_mm,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    res["dataset_name"] = dataset_name
    return res


# ---------------------------------------------------------------------------
# Manual Edit Re-Nesting & Live Validation
# ---------------------------------------------------------------------------

@app.post("/api/marker/renest")
async def api_marker_renest(request: Request) -> dict[str, Any]:
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Body phải là JSON object.")

    _, inp = _resolve_input_from_body(body)
    placements = body.get("placements")
    if not isinstance(placements, list):
        raise HTTPException(status_code=400, detail="Thiếu danh sách 'placements'.")

    locked_flags = body.get("locked_flags")
    if not isinstance(locked_flags, list):
        locked_flags = [bool(p.get("locked", False)) for p in placements]

    direction_mode = str(body.get("direction_mode") or "free_180")
    max_table_len = _parse_optional_float(body.get("max_table_length"), "max_table_length")
    min_gap_mm = _parse_nonneg_float(body.get("min_gap_mm"), "min_gap_mm")
    piece_angles = body.get("piece_angles") if isinstance(body.get("piece_angles"), dict) else None
    time_limit = float(body.get("time_limit_sec") or 2.5)

    try:
        renest_res = renest_with_locked(
            inp=inp,
            placements=placements,
            locked_flags=locked_flags,
            direction_mode=direction_mode,
            max_table_length=max_table_len,
            time_limit_sec=min(max(0.5, time_limit), 10.0),
            threads=min(4, get_cpu_count()),
            piece_angles=piece_angles,
            min_gap_mm=min_gap_mm,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc))

    # Optionally recalculate entire plan metrics if plan_context is provided
    plan_validation = None
    ctx = body.get("plan_context")
    if isinstance(ctx, dict) and isinstance(ctx.get("markers"), list) and isinstance(ctx.get("all_placements"), list):
        target_mid = int(ctx.get("marker_id", 1))
        other_pls = [
            {
                "marker_id": int(p["marker_id"]),
                "set_id": int(p["set_id"]),
                "size": str(p["size"]),
                "piece_id": str(p["piece_id"]),
                "vertices": p["vertices"],
            }
            for p in ctx["all_placements"]
            if int(p["marker_id"]) != target_mid
        ]
        new_pls = [
            {
                "marker_id": target_mid,
                "set_id": int(p["set_id"]),
                "size": str(p["size"]),
                "piece_id": str(p["piece_id"]),
                "vertices": p["vertices"],
            }
            for p in renest_res["placements"]
        ]
        plan_validation = validate_cutting_plan(
            inp=inp,
            out={"markers": ctx["markers"], "placements": other_pls + new_pls},
            direction_mode=direction_mode,
            max_plies_per_spread=ctx.get("max_plies_per_spread"),
            max_sets_per_marker=ctx.get("max_sets_per_marker"),
            max_table_length=max_table_len,
            runtime_seconds=float(ctx.get("runtime_seconds") or 0.0),
            piece_angles=piece_angles,
            min_gap_mm=min_gap_mm,
        )

    return {
        **renest_res,
        "plan_validation": plan_validation,
    }


@app.post("/api/validate")
async def api_validate(request: Request) -> dict[str, Any]:
    body = await request.json()
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Body phải là JSON object.")

    _, inp = _resolve_input_from_body(body)
    direction_mode = str(body.get("direction_mode") or "free_180")
    max_plies = _parse_optional_int(body.get("max_plies_per_spread"), "max_plies_per_spread")
    max_sets = _parse_optional_int(body.get("max_sets_per_marker"), "max_sets_per_marker")
    max_table_len = _parse_optional_float(body.get("max_table_length"), "max_table_length")
    min_gap_mm = _parse_nonneg_float(body.get("min_gap_mm"), "min_gap_mm")
    piece_angles = body.get("piece_angles") if isinstance(body.get("piece_angles"), dict) else None

    if body.get("mode") == "single_marker" or (body.get("placements") is not None and body.get("output") is None):
        placements = body.get("placements") or []
        res = validate_marker_placements(
            inp=inp,
            placements=placements,
            direction_mode=direction_mode,
            max_table_length=max_table_len,
            max_sets_per_marker=max_sets,
            piece_angles=piece_angles,
            min_gap_mm=min_gap_mm,
        )
        return res

    out = body.get("output")
    if out is None:
        raise HTTPException(status_code=400, detail="Thiếu trường 'output' hoặc 'placements'.")
    return validate_cutting_plan(
        inp=inp,
        out=out,
        direction_mode=direction_mode,
        max_plies_per_spread=max_plies,
        max_sets_per_marker=max_sets,
        max_table_length=max_table_len,
        runtime_seconds=float(body.get("runtime_seconds") or 0.0),
        piece_angles=piece_angles,
        min_gap_mm=min_gap_mm,
    )


# ---------------------------------------------------------------------------
# Exports (Official JSON & Cutting Plan Report HTML/CSV)
# ---------------------------------------------------------------------------

def _get_plan_from_job(job_id: str, plan_id: str | None) -> tuple[dict[str, Any], dict[str, Any]]:
    with _JOBS_LOCK:
        rec = _JOBS.get(job_id)
    if rec is None or rec.get("status") != "completed" or rec.get("result") is None:
        raise HTTPException(status_code=404, detail="Không tìm thấy kết quả kế hoạch cắt cho tác vụ này.")
    res = rec["result"]
    plans = res["plans"]
    target = None
    if plan_id:
        target = next((p for p in plans if p["plan_id"] == plan_id), None)
    if target is None:
        target = next((p for p in plans if p.get("recommended")), plans[0])
    return rec, target


@app.get("/api/plan/{job_id}/export/json")
def api_export_plan_json(job_id: str, plan_id: str | None = Query(default=None)):
    rec, plan = _get_plan_from_job(job_id, plan_id)
    stem = Path(rec["dataset_name"]).stem
    fname = f"cutting_plan_{stem}_{plan['plan_id']}.json"
    # Strict official schema ONLY: {"markers": [...], "placements": [...]}
    strict_payload = {
        "markers": plan["official_output"]["markers"],
        "placements": [
            {
                "marker_id": int(pl["marker_id"]),
                "set_id": int(pl["set_id"]),
                "size": str(pl["size"]),
                "piece_id": str(pl["piece_id"]),
                "vertices": pl["vertices"],
            }
            for pl in plan["official_output"]["placements"]
        ],
    }
    return JSONResponse(
        content=strict_payload,
        headers={"Content-Disposition": f'attachment; filename="{fname}"'},
    )


@app.get("/api/plan/{job_id}/export/report")
def api_export_plan_report(
    job_id: str,
    plan_id: str | None = Query(default=None),
    format: str = Query(default="html"),
):
    rec, plan = _get_plan_from_job(job_id, plan_id)
    stem = Path(rec["dataset_name"]).stem
    if format.lower() == "csv":
        csv_text = generate_report_csv(rec["dataset_name"], rec["input"], plan)
        return PlainTextResponse(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="cutting_plan_{stem}.csv"'},
        )
    html_text = generate_report_html(
        dataset_name=rec["dataset_name"],
        inp=rec["input"],
        plan_result=rec["result"],
        selected_plan=plan,
        team_config=_load_team_config(),
    )
    return HTMLResponse(
        content=html_text,
        headers={"Content-Disposition": f'inline; filename="cutting_plan_{stem}.html"'},
    )


@app.post("/api/export/report")
async def api_export_custom_report(request: Request):
    """Export HTML or CSV report for a manually edited plan directly from UI state."""
    body = await request.json()
    fmt = str(body.get("format") or "html").lower()
    dataset_name = str(body.get("dataset_name") or "cutting_plan.json")
    inp = body["input"]
    plan_result = body["plan_result"]
    selected_plan = body["selected_plan"]
    stem = Path(dataset_name).stem

    if fmt == "csv":
        csv_text = generate_report_csv(dataset_name, inp, selected_plan)
        return PlainTextResponse(
            content=csv_text,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="cutting_plan_{stem}.csv"'},
        )
    html_text = generate_report_html(
        dataset_name=dataset_name,
        inp=inp,
        plan_result=plan_result,
        selected_plan=selected_plan,
        team_config=_load_team_config(),
    )
    return HTMLResponse(content=html_text)


# ---------------------------------------------------------------------------
# Unified Single-Port Frontend Hosting (Cloudflare Tunnel Ready)
# ---------------------------------------------------------------------------

if FRONTEND_DIST.is_dir():
    assets_dir = FRONTEND_DIST / "assets"
    if assets_dir.is_dir():
        app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")

    @app.get("/{full_path:path}")
    def serve_spa(full_path: str):
        if full_path.startswith("api/") or full_path == "api":
            raise HTTPException(status_code=404, detail="API endpoint not found.")
        candidate = (FRONTEND_DIST / full_path).resolve()
        if full_path and candidate.is_file() and str(candidate).startswith(str(FRONTEND_DIST.resolve())):
            return FileResponse(str(candidate))
        index_html = FRONTEND_DIST / "index.html"
        if index_html.is_file():
            return FileResponse(str(index_html))
        raise HTTPException(status_code=404, detail="Frontend build not found.")
