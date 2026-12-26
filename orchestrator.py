#!/usr/bin/env python3
"""SPaDe Distributed Cluster Orchestrator Service (Control Plane, default port 8700).

Cleanly separates:
  - PLANNER (`backend/planner.py`): decides WHAT marker tasks to solve (short mixes,
    LP-priced 4..6-set stitch jobs, MILP 3 plans, polish).
  - ORCHESTRATOR (`orchestrator.py`): monitors live OS CPU%, RAM, thread headroom, and
    latency of every registered worker node; dispatches tasks to the optimal node;
    handles circuit-breaking, automatic failover retries, and hot-plug node registration.
  - WORKERS (`finals-worker` on Linux & Windows): expose `GET /health` + `POST /solve`.

Usage:
  uvicorn orchestrator:app --host 0.0.0.0 --port 8700
  # or: python orchestrator.py --port 8700 --config cluster_nodes.json
"""

from __future__ import annotations

import argparse
import asyncio
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import threading
import time
from typing import Any
import urllib.error
import urllib.request

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

from executor import DEFAULT_BIN, MarkerJob, run_finals_nest_local

REPO_ROOT = Path(__file__).resolve().parent
DEFAULT_CONFIG = REPO_ROOT / "cluster_nodes.json"


@dataclass
class NodeState:
    name: str
    url: str
    priority: int = 0  # 0 = primary remote worker, 1 = local reserve / secondary
    enabled: bool = True

    # Live telemetry refreshed by background heartbeat monitor
    status: str = "unknown"  # online | degraded | offline | unknown
    host: str = ""
    os_name: str = ""
    cpus: int = 0
    max_threads: int = 0
    remote_used_threads: int = 0
    remote_active_jobs: int = 0
    cpu_pct: float = 0.0
    ram_free_mb: int = 0
    ram_total_mb: int = 0
    bin_ready: bool = False
    latency_ms: float = 0.0
    last_seen_ts: float = 0.0
    last_error: str = ""

    # Immediate orchestrator-side scheduling & accounting
    inflight_threads: int = 0
    inflight_jobs: int = 0
    completed_jobs: int = 0
    failed_jobs: int = 0
    consecutive_failures: int = 0
    total_solve_sec: float = 0.0
    cooldown_until: float = 0.0

    def to_public_dict(self) -> dict[str, Any]:
        now = time.time()
        return {
            "name": self.name,
            "url": self.url,
            "priority": self.priority,
            "enabled": self.enabled,
            "status": self.status,
            "host": self.host,
            "os": self.os_name,
            "cpus": self.cpus,
            "max_threads": self.max_threads,
            "inflight_threads": self.inflight_threads,
            "inflight_jobs": self.inflight_jobs,
            "remote_used_threads": self.remote_used_threads,
            "remote_active_jobs": self.remote_active_jobs,
            "cpu_pct": round(self.cpu_pct, 1),
            "ram_free_mb": self.ram_free_mb,
            "ram_total_mb": self.ram_total_mb,
            "bin_ready": self.bin_ready,
            "latency_ms": round(self.latency_ms, 1),
            "completed_jobs": self.completed_jobs,
            "failed_jobs": self.failed_jobs,
            "avg_solve_sec": round(self.total_solve_sec / self.completed_jobs, 2) if self.completed_jobs else 0.0,
            "cooldown_remaining_sec": round(max(0.0, self.cooldown_until - now), 1),
            "last_seen_age_sec": round(now - self.last_seen_ts, 1) if self.last_seen_ts > 0 else None,
            "last_error": self.last_error,
        }


class ClusterOrchestrator:
    """Thread-safe CPU-aware task scheduler, health monitor, and failover dispatcher."""

    def __init__(
        self,
        heartbeat_sec: float = 2.0,
        cooldown_sec: float = 20.0,
        fallback_bin: str = DEFAULT_BIN,
    ) -> None:
        self.heartbeat_sec = max(0.5, heartbeat_sec)
        self.cooldown_sec = max(3.0, cooldown_sec)
        self.fallback_bin = fallback_bin
        self.started_at = time.time()

        self._lock = threading.Lock()
        self._cond = threading.Condition(self._lock)
        self._nodes: dict[str, NodeState] = {}
        self._stop = threading.Event()
        self._monitor_thread: threading.Thread | None = None

        self._total_dispatched = 0
        self._total_retries = 0
        self._total_local_fallbacks = 0
        self._recent_errors: list[str] = []

    # ------------------------------------------------------------------
    # Node Registry & Heartbeat Monitor
    # ------------------------------------------------------------------

    def load_config(self, path: Path) -> None:
        if not path.is_file():
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            nodes = data.get("nodes", data) if isinstance(data, dict) else data
            if isinstance(nodes, list):
                for item in nodes:
                    if not isinstance(item, dict) or not item.get("url"):
                        continue
                    name = str(item.get("name") or item["url"])
                    self.register_node(
                        name=name,
                        url=str(item["url"]),
                        priority=int(item.get("priority", 0)),
                        enabled=bool(item.get("enabled", True)),
                        probe_now=False,
                    )
        except Exception as e:
            print(f"[orchestrator] warning: failed to load {path}: {e}", flush=True)

    def register_node(
        self,
        name: str,
        url: str,
        priority: int = 0,
        enabled: bool = True,
        probe_now: bool = True,
    ) -> dict[str, Any]:
        clean_url = url.strip().rstrip("/")
        with self._lock:
            existing = self._nodes.get(name)
            if existing is not None:
                existing.url = clean_url
                existing.priority = int(priority)
                existing.enabled = bool(enabled)
                existing.cooldown_until = 0.0
                node = existing
            else:
                node = NodeState(
                    name=name,
                    url=clean_url,
                    priority=int(priority),
                    enabled=bool(enabled),
                )
                self._nodes[name] = node
            self._cond.notify_all()
        if probe_now:
            self._probe_one(name)
        with self._lock:
            return self._nodes[name].to_public_dict()

    def unregister_node(self, name: str) -> bool:
        with self._lock:
            removed = self._nodes.pop(name, None) is not None
            self._cond.notify_all()
            return removed

    def start_monitor(self) -> None:
        if self._monitor_thread is not None and self._monitor_thread.is_alive():
            return
        self._stop.clear()
        self.probe_all()
        self._monitor_thread = threading.Thread(
            target=self._monitor_loop,
            name="orchestrator-heartbeat",
            daemon=True,
        )
        self._monitor_thread.start()

    def stop_monitor(self) -> None:
        self._stop.set()

    def _monitor_loop(self) -> None:
        while not self._stop.wait(self.heartbeat_sec):
            self.probe_all()

    def probe_all(self) -> None:
        with self._lock:
            names = [n.name for n in self._nodes.values() if n.enabled]
        if not names:
            return
        with ThreadPoolExecutor(max_workers=min(12, len(names))) as ex:
            list(ex.map(self._probe_one, names))

    def _probe_one(self, name: str) -> None:
        with self._lock:
            node = self._nodes.get(name)
            if node is None or not node.enabled:
                return
            url = node.url
        t0 = time.perf_counter()
        try:
            req = urllib.request.Request(f"{url}/health", method="GET")
            with urllib.request.urlopen(req, timeout=2.5) as resp:
                info = json.loads(resp.read().decode("utf-8"))
            lat_ms = (time.perf_counter() - t0) * 1000.0
            now = time.time()
            with self._lock:
                n = self._nodes.get(name)
                if n is None:
                    return
                n.host = str(info.get("host") or name)
                n.os_name = str(info.get("os") or "unknown")
                n.cpus = int(info.get("cpus") or 1)
                n.max_threads = max(
                    1,
                    int(
                        info.get("max_threads")
                        or (int(info.get("slots", 1)) * int(info.get("threads_per_slot", 1)))
                    ),
                )
                n.remote_used_threads = int(info.get("used_threads") or 0)
                n.remote_active_jobs = int(info.get("active_jobs") or 0)
                n.cpu_pct = float(info.get("cpu_pct") or 0.0)
                n.ram_free_mb = int(info.get("ram_free_mb") or 0)
                n.ram_total_mb = int(info.get("ram_total_mb") or 0)
                n.bin_ready = bool(info.get("bin", True)) and bool(info.get("ok", True))
                n.latency_ms = lat_ms
                n.last_seen_ts = now
                n.last_error = ""
                if n.bin_ready:
                    if now >= n.cooldown_until:
                        n.status = "online"
                    else:
                        n.status = "degraded"
                else:
                    n.status = "degraded"
                    n.last_error = "finals-nest binary missing on worker"
                self._cond.notify_all()
        except Exception as e:
            with self._lock:
                n = self._nodes.get(name)
                if n is None:
                    return
                n.status = "offline"
                n.last_error = str(e)[:180]
                n.latency_ms = 0.0

    # ------------------------------------------------------------------
    # CPU-Aware Smart Scheduler & Failover Dispatcher
    # ------------------------------------------------------------------

    def _score_node(self, n: NodeState, eff_threads: int) -> float:
        """Lower score = better candidate. Balances thread headroom, real OS CPU%,
        external non-SPaDe CPU load, node priority (remote before local), and RTT latency."""
        thread_util = (n.inflight_threads + eff_threads) / max(1, n.max_threads)
        # Estimate external CPU load caused by owner's non-SPaDe applications
        own_est_pct = 100.0 * (n.inflight_threads / max(1, n.cpus))
        ext_cpu_pct = max(0.0, n.cpu_pct - own_est_pct)
        ext_penalty = 3.0 if ext_cpu_pct > 65.0 else (ext_cpu_pct / 100.0) * 0.45
        cpu_term = (n.cpu_pct / 100.0) * 0.30
        lat_term = min(1.0, n.latency_ms / 200.0) * 0.05
        return (n.priority * 10.0) + (0.60 * thread_util) + cpu_term + ext_penalty + lat_term

    def _acquire_best_node(
        self,
        want_threads: int,
        exclude: set[str],
        wait_sec: float = 15.0,
    ) -> tuple[str, str, int] | None:
        deadline = time.time() + max(0.0, wait_sec)
        with self._cond:
            while True:
                now = time.time()
                candidates: list[tuple[float, NodeState, int]] = []
                any_healthy_total = False

                for n in self._nodes.values():
                    if not n.enabled or n.name in exclude:
                        continue
                    if not n.bin_ready or n.max_threads <= 0:
                        continue
                    if n.status == "offline":
                        continue
                    if now < n.cooldown_until:
                        continue
                    if n.status == "degraded" and now >= n.cooldown_until:
                        n.status = "online"
                    if n.status != "online":
                        continue

                    any_healthy_total = True
                    eff_th = max(1, min(want_threads, n.max_threads))
                    avail = n.max_threads - n.inflight_threads
                    if avail >= eff_th:
                        score = self._score_node(n, eff_th)
                        candidates.append((score, n, eff_th))

                if candidates:
                    candidates.sort(key=lambda t: t[0])
                    _, chosen, eff_th = candidates[0]
                    chosen.inflight_threads += eff_th
                    chosen.inflight_jobs += 1
                    return chosen.name, chosen.url, eff_th

                if not any_healthy_total:
                    return None
                rem = deadline - now
                if rem <= 0.0:
                    return None
                self._cond.wait(timeout=min(0.5, rem))

    def _release_node(
        self,
        name: str,
        held_threads: int,
        ok: bool,
        solve_sec: float = 0.0,
        err_msg: str = "",
    ) -> None:
        with self._cond:
            n = self._nodes.get(name)
            if n is not None:
                n.inflight_threads = max(0, n.inflight_threads - held_threads)
                n.inflight_jobs = max(0, n.inflight_jobs - 1)
                if ok:
                    n.completed_jobs += 1
                    n.consecutive_failures = 0
                    n.total_solve_sec += solve_sec
                else:
                    n.failed_jobs += 1
                    n.consecutive_failures += 1
                    n.last_error = err_msg[:180]
                    # Brief 4s backoff on first transient network reset; full cooldown after >=2 consecutive failures
                    cd = 4.0 if n.consecutive_failures == 1 else self.cooldown_sec
                    n.cooldown_until = time.time() + cd
                    n.status = "degraded"
                    ts_s = time.strftime("%H:%M:%S")
                    self._recent_errors.append(f"[{ts_s}] {name}: {err_msg[:140]}")
                    if len(self._recent_errors) > 15:
                        self._recent_errors = self._recent_errors[-15:]
            self._cond.notify_all()

    def _post_solve(self, url: str, payload: dict[str, Any], eff_threads: int) -> dict[str, Any]:
        req_body = dict(payload)
        req_body["threads"] = eff_threads
        raw = json.dumps(req_body, separators=(",", ":")).encode("utf-8")
        req = urllib.request.Request(
            f"{url}/solve",
            data=raw,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        time_sec = float(payload.get("time_sec", 5.0))
        timeout = max(35.0, time_sec * 3.0 + 25.0)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def dispatch_one(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._total_dispatched += 1

        want_threads = max(1, int(payload.get("threads", 1)))
        exclude: set[str] = set()
        max_attempts = 3
        last_err = ""

        for attempt in range(max_attempts):
            wait_s = 20.0 if attempt == 0 else 5.0
            picked = self._acquire_best_node(want_threads, exclude, wait_sec=wait_s)
            if picked is None:
                break
            name, url, eff_th = picked
            t0 = time.perf_counter()
            try:
                data = self._post_solve(url, payload, eff_th)
                elapsed = time.perf_counter() - t0
                self._release_node(name, eff_th, ok=True, solve_sec=elapsed)
                data["worker"] = name
                data["worker_url"] = url
                data["attempts"] = attempt + 1
                return data
            except Exception as e:
                last_err = f"{name}: {e}"
                self._release_node(name, eff_th, ok=False, err_msg=str(e))
                exclude.add(name)
                with self._lock:
                    self._total_retries += 1

        # Ultimate safety fallback: execute locally on coordinator so Planner never crashes
        with self._lock:
            self._total_local_fallbacks += 1
        job = MarkerJob(
            job_key=str(payload.get("job_key") or "orch_fallback"),
            ratio=payload["ratio"],
            mode=str(payload.get("mode", "free_180")),
            time_sec=float(payload.get("time_sec", 5.0)),
            threads=min(want_threads, max(1, os.cpu_count() or 2)),
            seed=int(payload.get("seed", 1)),
            piece_angles=payload.get("piece_angles"),
            locked=payload.get("locked"),
            stitch_blocks=payload.get("stitch_blocks"),
            stale_sec=payload.get("stale_sec"),
            profile=payload.get("profile"),
            symmetry=payload.get("symmetry"),
        )
        res = run_finals_nest_local(
            json.dumps(payload["input"], separators=(",", ":")),
            job,
            bin_path=self.fallback_bin,
        )
        return {
            "placements": res.placements,
            "length_mm": res.length_mm,
            "util_pct": res.util_pct,
            "piece_area_mm2": res.piece_area_mm2,
            "sparrow_len_mm": res.sparrow_len_mm,
            "squeezed_mm": res.squeezed_mm,
            "max_viol_mm": res.max_viol_mm,
            "sec": res.sec,
            "worker": "coordinator-fallback",
            "worker_url": "local",
            "fallback_reason": last_err or "no healthy worker available",
        }

    def dispatch_batch(self, inp: dict[str, Any], jobs: list[dict[str, Any]]) -> list[dict[str, Any]]:
        if not jobs:
            return []
        cap = max(4, self.total_healthy_threads())
        out: list[dict[str, Any]] = []

        def _run_item(item: dict[str, Any]) -> dict[str, Any]:
            pl = dict(item)
            pl["input"] = inp
            res = self.dispatch_one(pl)
            res["job_key"] = item.get("job_key", "")
            return res

        with ThreadPoolExecutor(max_workers=min(cap, len(jobs))) as ex:
            futs = [ex.submit(_run_item, j) for j in jobs]
            for fut in as_completed(futs):
                out.append(fut.result())
        return out

    def total_healthy_threads(self) -> int:
        now = time.time()
        with self._lock:
            return sum(
                n.max_threads
                for n in self._nodes.values()
                if n.enabled and n.bin_ready and n.status == "online" and now >= n.cooldown_until
            )

    def status_snapshot(self) -> dict[str, Any]:
        now = time.time()
        with self._lock:
            nodes_list = [n.to_public_dict() for n in sorted(self._nodes.values(), key=lambda x: (x.priority, x.name))]
            online = [n for n in self._nodes.values() if n.enabled and n.bin_ready and n.status == "online" and now >= n.cooldown_until]
            primary_online = [n for n in online if n.priority == 0]
            total_max_th = sum(n.max_threads for n in online)
            primary_max_th = sum(n.max_threads for n in primary_online)
            total_inf_th = sum(n.inflight_threads for n in self._nodes.values())
            avg_cpu = (sum(n.cpu_pct for n in online) / len(online)) if online else 0.0
            return {
                "ok": True,
                "service": "spade-orchestrator",
                "uptime_sec": round(now - self.started_at, 1),
                "online_nodes": len(online),
                "total_nodes": len(self._nodes),
                "total_max_threads": total_max_th,
                "primary_remote_threads": primary_max_th,
                "total_inflight_threads": total_inf_th,
                "avg_cpu_pct": round(avg_cpu, 1),
                "total_dispatched": self._total_dispatched,
                "total_retries": self._total_retries,
                "total_local_fallbacks": self._total_local_fallbacks,
                "recent_errors": list(self._recent_errors),
                "nodes": nodes_list,
            }


# ---------------------------------------------------------------------------
# FastAPI Application
# ---------------------------------------------------------------------------

orchestrator = ClusterOrchestrator(
    heartbeat_sec=float(os.environ.get("ORCH_HEARTBEAT_SEC", "2.0")),
    cooldown_sec=float(os.environ.get("ORCH_COOLDOWN_SEC", "20.0")),
)
_API_EXECUTOR = ThreadPoolExecutor(max_workers=128, thread_name_prefix="orch-api")

app = FastAPI(title="SPaDe Cluster Orchestrator", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def _on_startup() -> None:
    cfg_path = Path(os.environ.get("SPADE_CLUSTER_CONFIG", str(DEFAULT_CONFIG)))
    orchestrator.load_config(cfg_path)
    orchestrator.start_monitor()


@app.on_event("shutdown")
def _on_shutdown() -> None:
    orchestrator.stop_monitor()


@app.get("/health")
def api_health() -> dict[str, Any]:
    st = orchestrator.status_snapshot()
    return {
        "ok": True,
        "online_nodes": st["online_nodes"],
        "total_nodes": st["total_nodes"],
        "total_max_threads": st["total_max_threads"],
        "primary_remote_threads": st["primary_remote_threads"],
        "total_inflight_threads": st["total_inflight_threads"],
        "avg_cpu_pct": st["avg_cpu_pct"],
    }


@app.get("/status")
def api_status() -> dict[str, Any]:
    return orchestrator.status_snapshot()


@app.post("/nodes")
async def api_register_node(request: Request) -> dict[str, Any]:
    body = await request.json()
    if not isinstance(body, dict) or not body.get("name") or not body.get("url"):
        raise HTTPException(status_code=400, detail="Cần truyền 'name' và 'url'.")
    loop = asyncio.get_running_loop()
    node = await loop.run_in_executor(
        _API_EXECUTOR,
        lambda: orchestrator.register_node(
            name=str(body["name"]),
            url=str(body["url"]),
            priority=int(body.get("priority", 0)),
            enabled=bool(body.get("enabled", True)),
            probe_now=True,
        ),
    )
    return {"registered": True, "node": node}


@app.delete("/nodes/{name}")
def api_delete_node(name: str) -> dict[str, Any]:
    if not orchestrator.unregister_node(name):
        raise HTTPException(status_code=404, detail=f"Không tìm thấy node '{name}'.")
    return {"deleted": True, "name": name}


@app.post("/probe")
async def api_probe_now() -> dict[str, Any]:
    loop = asyncio.get_running_loop()
    await loop.run_in_executor(_API_EXECUTOR, orchestrator.probe_all)
    return orchestrator.status_snapshot()


@app.post("/dispatch")
async def api_dispatch(request: Request) -> dict[str, Any]:
    body = await request.json()
    if not isinstance(body, dict) or "input" not in body or "ratio" not in body:
        raise HTTPException(status_code=400, detail="Cần truyền 'input' và 'ratio'.")
    loop = asyncio.get_running_loop()
    try:
        return await loop.run_in_executor(_API_EXECUTOR, orchestrator.dispatch_one, body)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/dispatch_batch")
async def api_dispatch_batch(request: Request) -> dict[str, Any]:
    body = await request.json()
    if not isinstance(body, dict) or "input" not in body or not isinstance(body.get("jobs"), list):
        raise HTTPException(status_code=400, detail="Cần truyền 'input' và danh sách 'jobs'.")
    loop = asyncio.get_running_loop()
    try:
        results = await loop.run_in_executor(
            _API_EXECUTOR, orchestrator.dispatch_batch, body["input"], body["jobs"]
        )
        return {"results": results}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


def main() -> None:
    p = argparse.ArgumentParser(description="SPaDe Distributed Cluster Orchestrator")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8700)
    p.add_argument("--config", default=str(DEFAULT_CONFIG))
    args = p.parse_args()
    os.environ["SPADE_CLUSTER_CONFIG"] = args.config
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
