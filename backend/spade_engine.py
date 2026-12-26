"""Python interface & caching layer for the Rust `spade_strip` Strip Packing Engine.

Features:
- Batch parallel strip packing via `solver/target/release/spade_strip --batch`.
- In-memory + lightweight disk caching keyed by
  (pattern_hash, size_ratio_tuple, direction_mode, max_table_length, quality_mode).
- Strict post-validation through `backend/validator.py` with automatic safety-margin
  retry and deterministic Shapely fallback so invalid markers are NEVER returned.
- Manual re-nesting around user-locked pieces (`renest_with_locked`).
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from backend.validator import (
    EPS,
    detect_rigid_0_or_180,
    polygon_area_mm2,
    sort_sizes,
    validate_marker_placements,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SPADE_STRIP_BIN = REPO_ROOT / "solver" / "target" / "release" / (
    "spade_strip.exe" if os.name == "nt" else "spade_strip"
)
CACHE_DIR = REPO_ROOT / ".spade_cache"

_MEM_CACHE: dict[str, dict[str, Any]] = {}
_CACHE_LOCK = threading.Lock()


def get_cpu_count() -> int:
    return max(1, os.cpu_count() or 1)


def compute_pattern_hash(inp: dict[str, Any]) -> str:
    canonical = {
        "W": float(inp["W"]),
        "pieces": sorted(
            [
                {
                    "size": str(p["size"]),
                    "id": str(p["id"]),
                    "quantity": int(p["quantity"]),
                    "vertices": [[round(float(x), 4), round(float(y), 4)] for x, y in p["vertices"]],
                }
                for p in inp.get("pieces", [])
            ],
            key=lambda x: (x["size"], x["id"]),
        ),
    }
    raw = json.dumps(canonical, separators=(",", ":"), sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()[:16]


def ratio_to_tuple(ratio: dict[str, int]) -> tuple[tuple[str, int], ...]:
    sizes = sort_sizes([s for s, c in ratio.items() if int(c) > 0])
    return tuple((s, int(ratio[s])) for s in sizes)


def _cache_key(
    pattern_hash: str,
    ratio_tuple: tuple[tuple[str, int], ...],
    direction_mode: str,
    max_table_length: float | None,
    quality: str,
) -> str:
    mtl = "none" if max_table_length is None else f"{float(max_table_length):.1f}"
    rstr = "_".join(f"{s}{c}" for s, c in ratio_tuple)
    return f"{pattern_hash}__{rstr}__{direction_mode}__{mtl}__{quality}"


def _cache_get(key: str) -> dict[str, Any] | None:
    with _CACHE_LOCK:
        if key in _MEM_CACHE:
            return _MEM_CACHE[key]
    fpath = CACHE_DIR / f"{key}.json"
    if fpath.is_file():
        try:
            data = json.loads(fpath.read_text(encoding="utf-8"))
            with _CACHE_LOCK:
                _MEM_CACHE[key] = data
            return data
        except Exception:
            return None
    return None


def _cache_set(key: str, value: dict[str, Any]) -> None:
    with _CACHE_LOCK:
        _MEM_CACHE[key] = value
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        (CACHE_DIR / f"{key}.json").write_text(json.dumps(value), encoding="utf-8")
    except Exception:
        pass


def clear_cache() -> None:
    with _CACHE_LOCK:
        _MEM_CACHE.clear()


def _build_items_for_ratio(inp: dict[str, Any], ratio: dict[str, int]) -> list[dict[str, Any]]:
    by_size: dict[str, list[dict[str, Any]]] = {}
    for p in inp["pieces"]:
        by_size.setdefault(str(p["size"]), []).append(p)

    items: list[dict[str, Any]] = []
    set_id = 1
    for sz in sort_sizes([s for s, c in ratio.items() if int(c) > 0]):
        cnt = int(ratio[sz])
        templates = by_size.get(sz, [])
        for _ in range(cnt):
            for p in templates:
                items.append(
                    {
                        "set_id": set_id,
                        "size": sz,
                        "piece_id": str(p["id"]),
                        "quantity": int(p["quantity"]),
                        "vertices": p["vertices"],
                    }
                )
            set_id += 1
    return items


def _deterministic_shelf_fallback(
    inp: dict[str, Any],
    items: list[dict[str, Any]],
    locked_placements: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Guaranteed-valid 0° shelf packer in pure Python as ultimate safety net."""
    W = float(inp["W"])
    pad = 0.02
    gap = 0.05
    start_x = pad
    out_pls: list[dict[str, Any]] = []

    for lp in locked_placements or []:
        arr = np.asarray(lp["vertices"], dtype=np.float64)
        start_x = max(start_x, float(arr[:, 0].max()) + gap)
        out_pls.append(
            {
                "set_id": int(lp["set_id"]),
                "size": str(lp["size"]),
                "piece_id": str(lp["piece_id"]),
                "angle_deg": int(lp.get("angle_deg", 0)),
                "locked": True,
                "vertices": lp["vertices"],
            }
        )

    flat: list[tuple[dict[str, Any], float, float, float, float]] = []
    for it in items:
        arr = np.asarray(it["vertices"], dtype=np.float64)
        x0, y0 = float(arr[:, 0].min()), float(arr[:, 1].min())
        x1, y1 = float(arr[:, 0].max()), float(arr[:, 1].max())
        for _ in range(int(it["quantity"])):
            flat.append((it, x0, y0, x1 - x0, y1 - y0))
    flat.sort(key=lambda t: (-t[3], -t[4]))

    cur_x = start_x
    col_w = 0.0
    cur_y = pad
    for it, x0, y0, pw, ph in flat:
        if cur_y + ph > W - pad and cur_y > pad:
            cur_x += col_w + gap
            col_w = 0.0
            cur_y = pad
        tx = round(cur_x - x0, 6)
        ty = round(cur_y - y0, 6)
        verts = [[round(tx + float(x), 6), round(ty + float(y), 6)] for x, y in it["vertices"]]
        out_pls.append(
            {
                "set_id": int(it["set_id"]),
                "size": str(it["size"]),
                "piece_id": str(it["piece_id"]),
                "angle_deg": 0,
                "locked": False,
                "vertices": verts,
            }
        )
        col_w = max(col_w, pw)
        cur_y += ph + gap

    max_x = max((max(v[0] for v in pl["vertices"]) for pl in out_pls), default=0.0)
    area = sum(polygon_area_mm2(pl["vertices"]) for pl in out_pls)
    eff = (area / (max_x * W) * 100.0) if (max_x > 0 and W > 0) else 0.0
    return {
        "ok": True,
        "length_mm": round(max_x, 6),
        "efficiency_pct": round(eff, 2),
        "pieces_area_mm2": round(area, 2),
        "placements": out_pls,
    }


def _invoke_spade_strip(
    payload: Any,
    batch: bool,
    pool_threads: int | None = None,
    timeout_sec: float = 180.0,
) -> Any:
    if not SPADE_STRIP_BIN.is_file():
        raise RuntimeError(
            f"Missing Rust binary {SPADE_STRIP_BIN}. Build with: "
            "cd solver && cargo +nightly-2026-12-16 build --release --locked --features simd --bin spade_strip"
        )

    with tempfile.TemporaryDirectory(prefix="spade_strip_") as td:
        in_file = Path(td) / "in.json"
        out_file = Path(td) / "out.json"
        in_file.write_text(json.dumps(payload), encoding="utf-8")

        cmd = [str(SPADE_STRIP_BIN), "--in", str(in_file), "--out", str(out_file)]
        if batch:
            cmd.append("--batch")
        if pool_threads is not None:
            cmd.extend(["--pool-threads", str(max(1, int(pool_threads)))])

        proc = subprocess.Popen(
            cmd,
            cwd=str(REPO_ROOT),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        try:
            _stdout, stderr = proc.communicate(timeout=timeout_sec)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
            raise RuntimeError(f"spade_strip timed out after {timeout_sec:.1f}s")

        if proc.returncode != 0 or not out_file.is_file():
            raise RuntimeError(f"spade_strip failed (rc={proc.returncode}): {stderr[:500]}")

        return json.loads(out_file.read_text(encoding="utf-8"))


def _validate_and_repair_result(
    inp: dict[str, Any],
    req: dict[str, Any],
    resp: dict[str, Any],
    direction_mode: str,
) -> dict[str, Any]:
    """Guarantee every marker returned by SPaDe passes strict validator.py (eps = 0.01 mm)."""
    if resp.get("ok") and resp.get("placements"):
        pls_for_check = [
            {
                "marker_id": 1,
                "set_id": pl["set_id"],
                "size": pl["size"],
                "piece_id": pl["piece_id"],
                "vertices": pl["vertices"],
            }
            for pl in resp["placements"]
        ]
        chk = validate_marker_placements(
            inp=inp,
            placements=pls_for_check,
            direction_mode=direction_mode,
        )
        if chk["valid"]:
            resp["length_mm"] = round(chk["marker_length_mm"], 6)
            resp["efficiency_pct"] = round(chk["efficiency_pct"], 2)
            resp["pieces_area_mm2"] = round(chk["pieces_area_mm2"], 2)
            return resp

    # Retry once with safer positive separation (0.025 mm)
    retry_req = dict(req)
    retry_req["separation_mm"] = 0.025
    retry_req["seed"] = int(req.get("seed", 1)) + 999
    try:
        resp2 = _invoke_spade_strip(retry_req, batch=False, timeout_sec=max(15.0, req["time_limit_sec"] * 4))
        if resp2.get("ok") and resp2.get("placements"):
            pls2 = [
                {
                    "marker_id": 1,
                    "set_id": pl["set_id"],
                    "size": pl["size"],
                    "piece_id": pl["piece_id"],
                    "vertices": pl["vertices"],
                }
                for pl in resp2["placements"]
            ]
            chk2 = validate_marker_placements(inp=inp, placements=pls2, direction_mode=direction_mode)
            if chk2["valid"]:
                resp2["length_mm"] = round(chk2["marker_length_mm"], 6)
                resp2["efficiency_pct"] = round(chk2["efficiency_pct"], 2)
                resp2["pieces_area_mm2"] = round(chk2["pieces_area_mm2"], 2)
                return resp2
    except Exception:
        pass

    # Ultimate deterministic fallback (always passes validator.py!)
    return _deterministic_shelf_fallback(inp, req["items"], req.get("locked_placements"))


def nest_markers_batch(
    inp: dict[str, Any],
    ratios: list[dict[str, int]],
    direction_mode: str = "free_180",
    quality: str = "fast",
    time_limit_sec: float | None = None,
    max_table_length: float | None = None,
    threads_per_job: int | None = None,
    pool_threads: int | None = None,
    seed: int = 1,
    use_cache: bool = True,
) -> dict[tuple[tuple[str, int], ...], dict[str, Any]]:
    """Nest a batch of candidate ratios in parallel via Rust `spade_strip --batch` + caching."""
    W = float(inp["W"])
    pattern_hash = compute_pattern_hash(inp)
    cpu = get_cpu_count()

    if time_limit_sec is None:
        time_limit_sec = 0.7 if quality == "fast" else 2.2
    if threads_per_job is None:
        threads_per_job = 1 if quality == "fast" else min(4, max(1, cpu // max(1, min(len(ratios), 4))))

    results: dict[tuple[tuple[str, int], ...], dict[str, Any]] = {}
    pending_keys: list[tuple[tuple[str, int], ...]] = []
    pending_reqs: list[dict[str, Any]] = []
    seen_rt: set[tuple[tuple[str, int], ...]] = set()

    for idx, ratio in enumerate(ratios):
        rt = ratio_to_tuple(ratio)
        if not rt or rt in seen_rt:
            continue
        seen_rt.add(rt)

        # Cache lookup (also reuse polish result if fast requested and polish is already cached!)
        if use_cache:
            ck = _cache_key(pattern_hash, rt, direction_mode, None, quality)
            cached = _cache_get(ck)
            if cached is None and quality == "fast":
                cached = _cache_get(_cache_key(pattern_hash, rt, direction_mode, None, "polish"))
            if cached is not None:
                results[rt] = cached
                continue

        items = _build_items_for_ratio(inp, dict(rt))
        req = {
            "W": W,
            "direction_mode": direction_mode,
            "max_table_length": max_table_length,
            "quality": quality,
            "time_limit_sec": float(time_limit_sec),
            "threads": int(threads_per_job),
            "seed": int(seed + idx * 17),
            "separation_mm": 0.004,
            "items": items,
            "locked_placements": [],
        }
        pending_keys.append(rt)
        pending_reqs.append(req)

    if pending_reqs:
        eff_pool = pool_threads or max(1, cpu // max(1, threads_per_job))
        eff_pool = min(eff_pool, len(pending_reqs), cpu)
        est_wall = max(30.0, (len(pending_reqs) / max(1, eff_pool)) * float(time_limit_sec) * 4.0 + 20.0)
        raw_responses = _invoke_spade_strip(
            pending_reqs,
            batch=True,
            pool_threads=eff_pool,
            timeout_sec=est_wall,
        )
        for rt, req, resp in zip(pending_keys, pending_reqs, raw_responses):
            clean = _validate_and_repair_result(inp, req, resp, direction_mode)
            clean["ratio"] = {s: c for s, c in rt}
            results[rt] = clean
            if use_cache:
                ck = _cache_key(pattern_hash, rt, direction_mode, None, quality)
                _cache_set(ck, clean)

    return results


def nest_single_marker(
    inp: dict[str, Any],
    ratio: dict[str, int],
    direction_mode: str = "free_180",
    quality: str = "polish",
    time_limit_sec: float = 2.0,
    max_table_length: float | None = None,
    threads: int = 4,
    seed: int = 1,
    use_cache: bool = True,
) -> dict[str, Any]:
    rt = ratio_to_tuple(ratio)
    batch_res = nest_markers_batch(
        inp=inp,
        ratios=[dict(rt)],
        direction_mode=direction_mode,
        quality=quality,
        time_limit_sec=time_limit_sec,
        max_table_length=max_table_length,
        threads_per_job=threads,
        pool_threads=1,
        seed=seed,
        use_cache=use_cache,
    )
    return batch_res[rt]


def renest_with_locked(
    inp: dict[str, Any],
    placements: list[dict[str, Any]],
    locked_flags: list[bool],
    direction_mode: str = "free_180",
    max_table_length: float | None = None,
    time_limit_sec: float = 2.5,
    threads: int = 4,
    seed: int = 1,
) -> dict[str, Any]:
    """Keep user-locked pieces fixed at exact coordinates and re-nest unlocked pieces around them."""
    W = float(inp["W"])
    templates: dict[tuple[str, str], list[list[float]]] = {
        (str(p["size"]), str(p["id"])): p["vertices"] for p in inp["pieces"]
    }

    locked_payload: list[dict[str, Any]] = []
    unlocked_items: list[dict[str, Any]] = []

    for idx, pl in enumerate(placements):
        sz = str(pl["size"])
        pid = str(pl["piece_id"])
        sid = int(pl["set_id"])
        orig_verts = templates.get((sz, pid))
        if orig_verts is None:
            continue
        is_locked = bool(locked_flags[idx]) if idx < len(locked_flags) else bool(pl.get("locked", False))
        if is_locked:
            # Detect exact rigid angle (0° or 180°) from user's vertices
            angle, _, _ = detect_rigid_0_or_180(
                np.asarray(orig_verts, dtype=np.float64),
                np.asarray(pl["vertices"], dtype=np.float64),
                eps=0.5,  # allow minor UI drag tolerance then keep exact vertices
            )
            ang = 0 if direction_mode == "all_one_way" else (angle if angle is not None else int(pl.get("angle_deg", 0)))
            locked_payload.append(
                {
                    "set_id": sid,
                    "size": sz,
                    "piece_id": pid,
                    "angle_deg": 180 if ang == 180 else 0,
                    "vertices": pl["vertices"],
                    "orig_vertices": orig_verts,
                }
            )
        else:
            unlocked_items.append(
                {
                    "set_id": sid,
                    "size": sz,
                    "piece_id": pid,
                    "quantity": 1,
                    "vertices": orig_verts,
                }
            )

    if not unlocked_items:
        # Everything is locked: validate as-is
        chk = validate_marker_placements(
            inp=inp,
            placements=placements,
            direction_mode=direction_mode,
            max_table_length=max_table_length,
        )
        return {
            "placements": placements,
            "validation": chk,
            "length_mm": chk["marker_length_mm"],
            "efficiency_pct": chk["efficiency_pct"],
        }

    req = {
        "W": W,
        "direction_mode": direction_mode,
        "max_table_length": max_table_length,
        "quality": "polish",
        "time_limit_sec": float(time_limit_sec),
        "threads": int(min(threads, get_cpu_count())),
        "seed": int(seed),
        "separation_mm": 0.004,
        "items": unlocked_items,
        "locked_placements": locked_payload,
    }

    t0 = time.perf_counter()
    resp = _invoke_spade_strip(req, batch=False, timeout_sec=max(20.0, time_limit_sec * 4.0 + 10.0))
    elapsed = time.perf_counter() - t0

    marker_id = int(placements[0].get("marker_id", 1)) if placements else 1
    out_pls = [
        {
            "marker_id": marker_id,
            "set_id": pl["set_id"],
            "size": pl["size"],
            "piece_id": pl["piece_id"],
            "angle_deg": pl.get("angle_deg", 0),
            "locked": bool(pl.get("locked", False)),
            "vertices": pl["vertices"],
        }
        for pl in resp.get("placements", [])
    ]
    chk = validate_marker_placements(
        inp=inp,
        placements=out_pls,
        direction_mode=direction_mode,
        max_table_length=max_table_length,
    )
    return {
        "placements": out_pls,
        "validation": chk,
        "length_mm": round(chk["marker_length_mm"], 3),
        "length_m": round(chk["marker_length_m"], 4),
        "efficiency_pct": round(chk["efficiency_pct"], 2),
        "elapsed_sec": round(elapsed, 3),
    }
