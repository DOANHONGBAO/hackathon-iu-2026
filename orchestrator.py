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
import gzip
import hashlib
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
from fastapi.responses import HTMLResponse
import httpx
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
    last_uptime_sec: int = 0
    ema_rtt_sec: float = 0.05
    ema_overhead_sec: float = 1.0
    slow_strikes: int = 0
    cached_input_hashes: set[str] = field(default_factory=set)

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
            "ema_rtt_ms": round(self.ema_rtt_sec * 1000.0, 1),
            "ema_overhead_sec": round(self.ema_overhead_sec, 2),
            "slow_strikes": self.slow_strikes,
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
        self._run_nodes: dict[str, set[str]] = {}
        self._cancelled_runs: dict[str, float] = {}
        # Persistent HTTP/1.1 Keep-Alive connection pool + automatic gzip response decoding
        # (eliminates repeated TCP handshakes & slow-start over high-RTT Tailscale DERP relays!)
        self._http = httpx.Client(
            limits=httpx.Limits(max_connections=160, max_keepalive_connections=80, keepalive_expiry=55.0),
            headers={"Accept-Encoding": "gzip"},
        )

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
            resp = self._http.get(f"{url}/health", timeout=4.5)
            resp.raise_for_status()
            info = resp.json()
            lat_ms = (time.perf_counter() - t0) * 1000.0
            now = time.time()
            with self._lock:
                n = self._nodes.get(name)
                if n is None:
                    return
                up_s = int(info.get("uptime_sec") or 0)
                if up_s < n.last_uptime_sec:
                    n.cached_input_hashes.clear()
                n.last_uptime_sec = up_s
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
                rtt_s = lat_ms / 1000.0
                if n.last_seen_ts <= 0.0:
                    n.ema_rtt_sec = rtt_s
                else:
                    n.ema_rtt_sec = 0.30 * rtt_s + 0.70 * n.ema_rtt_sec
                n.latency_ms = lat_ms
                n.last_seen_ts = now
                n.last_error = ""
                if lat_ms > 800.0:
                    n.slow_strikes += 1
                    if n.slow_strikes >= 2:
                        n.cooldown_until = max(n.cooldown_until, now + 15.0)
                        n.last_error = f"high heartbeat latency ({lat_ms:.0f}ms)"
                elif lat_ms <= 500.0 and n.slow_strikes > 0:
                    n.slow_strikes = max(0, n.slow_strikes - 1)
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
    # CPU-Aware Smart Scheduler, Straggler Quarantine & Cooperative Cancel
    # ------------------------------------------------------------------

    def _node_margin(self, n: NodeState) -> float:
        """Dynamic per-node wall-clock overhead margin (RTT + LP2/NFP/CPU overhead)."""
        return max(0.8, min(8.0, 2.0 * n.ema_rtt_sec + n.ema_overhead_sec + 0.5))

    def _is_run_cancelled(self, run_id: str | None) -> bool:
        if not run_id:
            return False
        with self._lock:
            return run_id in self._cancelled_runs

    def _prune_cancelled_runs_locked(self) -> None:
        cutoff = time.monotonic() - 180.0
        stale = [rid for rid, ts in self._cancelled_runs.items() if ts < cutoff]
        for rid in stale:
            self._cancelled_runs.pop(rid, None)
            self._run_nodes.pop(rid, None)

    def cancel_run(self, run_id: str) -> dict[str, Any]:
        """Mark `run_id` cancelled and broadcast best-effort `POST /cancel` to workers."""
        if not run_id:
            return {"ok": False, "run_id": "", "notified": 0}
        with self._lock:
            self._prune_cancelled_runs_locked()
            self._cancelled_runs[run_id] = time.monotonic()
            participating = set(self._run_nodes.pop(run_id, set()))
            targets: list[tuple[str, str]] = []
            seen_names: set[str] = set()
            for n in self._nodes.values():
                if not n.enabled:
                    continue
                if n.name in participating or n.status in ("online", "degraded") or n.inflight_jobs > 0:
                    if n.name not in seen_names:
                        seen_names.add(n.name)
                        targets.append((n.name, n.url))
            self._cond.notify_all()

        if not targets:
            return {"ok": True, "run_id": run_id, "notified": 0, "acknowledged": 0}

        body = json.dumps({"run_id": run_id}, separators=(",", ":")).encode("utf-8")
        cancel_timeout = httpx.Timeout(connect=0.25, read=0.35, write=0.25, pool=0.25)

        def _send_cancel(item: tuple[str, str]) -> bool:
            _name, url = item
            try:
                resp = self._http.post(
                    f"{url}/cancel",
                    content=body,
                    headers={"Content-Type": "application/json"},
                    timeout=cancel_timeout,
                )
                return 200 <= resp.status_code < 300
            except Exception:
                return False

        ack = 0
        with ThreadPoolExecutor(max_workers=min(16, len(targets))) as ex:
            for ok in ex.map(_send_cancel, targets):
                if ok:
                    ack += 1
        return {"ok": True, "run_id": run_id, "notified": len(targets), "acknowledged": ack}

    def _score_node(self, n: NodeState, eff_threads: int, rem_wall: float | None = None) -> float:
        """Lower score = better candidate. Balances thread saturation while strongly
        penalizing high-RTT / high-overhead stragglers, especially near a run deadline."""
        thread_util = (n.inflight_threads + eff_threads) / max(1, n.max_threads)
        # Estimate external CPU load caused by non-SPaDe applications
        own_est_pct = 100.0 * (n.inflight_threads / max(1, n.cpus))
        ext_cpu_pct = max(0.0, n.cpu_pct - own_est_pct)
        ext_penalty = 2.5 if ext_cpu_pct > 75.0 else (ext_cpu_pct / 100.0) * 0.12
        cpu_term = (n.cpu_pct / 100.0) * 0.10
        overhead_term = min(3.0, n.ema_overhead_sec / 4.0) * 0.45
        lat_term = min(2.0, n.ema_rtt_sec / 0.25) * 0.35
        late_penalty = 0.0
        if rem_wall is not None and rem_wall < 25.0:
            if self._node_margin(n) >= rem_wall * 0.35:
                late_penalty = 4.0
        return (
            (n.priority * 10.0)
            + (1.20 * thread_util)
            + cpu_term
            + ext_penalty
            + overhead_term
            + lat_term
            + late_penalty
        )

    def _acquire_best_node(
        self,
        want_threads: int,
        exclude: set[str],
        wait_sec: float = 15.0,
        job_deadline: float | None = None,
        run_id: str | None = None,
    ) -> tuple[str, str, int, float] | None:
        deadline = time.monotonic() + max(0.0, wait_sec)
        if job_deadline is not None:
            deadline = min(deadline, job_deadline - 1.2)
        with self._cond:
            while True:
                if run_id and run_id in self._cancelled_runs:
                    return None
                now_mono = time.monotonic()
                now_wall = time.time()
                rem_wall = (job_deadline - now_mono) if job_deadline is not None else None
                if rem_wall is not None and rem_wall < 1.2:
                    return None

                candidates: list[tuple[float, NodeState, int]] = []
                any_healthy_total = False

                for n in self._nodes.values():
                    if not n.enabled or n.name in exclude:
                        continue
                    if not n.bin_ready or n.max_threads <= 0:
                        continue
                    if n.status == "offline":
                        continue
                    if now_wall < n.cooldown_until:
                        continue
                    if n.status == "degraded" and now_wall >= n.cooldown_until:
                        n.status = "online"
                    if n.status != "online":
                        continue

                    any_healthy_total = True
                    eff_th = max(1, min(want_threads, n.max_threads))
                    avail = n.max_threads - n.inflight_threads
                    if avail >= eff_th:
                        score = self._score_node(n, eff_th, rem_wall=rem_wall)
                        candidates.append((score, n, eff_th))

                if candidates:
                    candidates.sort(key=lambda t: t[0])
                    _, chosen, eff_th = candidates[0]
                    chosen.inflight_threads += eff_th
                    chosen.inflight_jobs += 1
                    margin = self._node_margin(chosen)
                    if run_id:
                        self._run_nodes.setdefault(run_id, set()).add(chosen.name)
                    return chosen.name, chosen.url, eff_th, margin

                if not any_healthy_total:
                    return None
                rem_wait = deadline - now_mono
                if rem_wait <= 0.0:
                    return None
                self._cond.wait(timeout=min(0.35, rem_wait))

    def _release_node(
        self,
        name: str,
        held_threads: int,
        ok: bool,
        solve_sec: float = 0.0,
        req_time_sec: float = 0.0,
        err_msg: str = "",
        cancelled: bool = False,
    ) -> None:
        with self._cond:
            n = self._nodes.get(name)
            if n is not None:
                n.inflight_threads = max(0, n.inflight_threads - held_threads)
                n.inflight_jobs = max(0, n.inflight_jobs - 1)
                if cancelled:
                    # Intentional run cancellation: release slot cleanly without penalizing node health
                    pass
                elif ok:
                    n.completed_jobs += 1
                    n.consecutive_failures = 0
                    n.total_solve_sec += solve_sec
                    if req_time_sec > 0.0:
                        overhead = max(0.0, solve_sec - req_time_sec)
                        alpha = 0.50 if n.completed_jobs == 1 else 0.30
                        n.ema_overhead_sec = min(15.0, max(0.1, alpha * overhead + (1.0 - alpha) * n.ema_overhead_sec))
                        if solve_sec > req_time_sec + max(6.0, 0.5 * req_time_sec):
                            n.slow_strikes += 1
                            if n.slow_strikes >= 2:
                                n.cooldown_until = max(n.cooldown_until, time.time() + 15.0)
                                n.status = "degraded"
                                msg = f"straggler ({solve_sec:.1f}s vs req {req_time_sec:.1f}s)"
                                n.last_error = msg
                                ts_s = time.strftime("%H:%M:%S")
                                self._recent_errors.append(f"[{ts_s}] {name}: {msg}")
                                if len(self._recent_errors) > 15:
                                    self._recent_errors = self._recent_errors[-15:]
                        else:
                            n.slow_strikes = 0
                else:
                    n.failed_jobs += 1
                    n.consecutive_failures += 1
                    n.last_error = err_msg[:180]
                    # 2-level exponential Circuit Breaker: 10s on first failure, 20s..60s on repeated failures
                    if n.consecutive_failures == 1:
                        cd = 10.0
                    else:
                        cd = min(60.0, 20.0 * (2 ** (n.consecutive_failures - 2)))
                    n.cooldown_until = time.time() + cd
                    n.status = "degraded"
                    ts_s = time.strftime("%H:%M:%S")
                    self._recent_errors.append(f"[{ts_s}] {name}: {err_msg[:140]}")
                    if len(self._recent_errors) > 15:
                        self._recent_errors = self._recent_errors[-15:]
            self._cond.notify_all()

    def _post_solve(
        self,
        node_name: str,
        url: str,
        payload: dict[str, Any],
        eff_threads: int,
        input_hash: str,
        eff_time_sec: float,
        http_timeout: httpx.Timeout,
        run_id: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            n = self._nodes.get(node_name)
            has_cached_inp = bool(n is not None and input_hash and input_hash in n.cached_input_hashes)

        for send_full_input in ((False, True) if has_cached_inp else (True,)):
            req_body = dict(payload)
            req_body["threads"] = eff_threads
            req_body["time_sec"] = round(float(eff_time_sec), 3)
            req_body.pop("max_wall_sec", None)
            if run_id:
                req_body["run_id"] = run_id
            if input_hash:
                req_body["input_hash"] = input_hash
                if not send_full_input:
                    req_body.pop("input", None)
            raw = json.dumps(req_body, separators=(",", ":")).encode("utf-8")
            if len(raw) > 512:
                body_bytes = gzip.compress(raw, compresslevel=1)
                headers = {
                    "Content-Type": "application/json",
                    "Content-Encoding": "gzip",
                    "Accept-Encoding": "gzip",
                }
            else:
                body_bytes = raw
                headers = {
                    "Content-Type": "application/json",
                    "Accept-Encoding": "gzip",
                }
            resp = self._http.post(
                f"{url}/solve",
                content=body_bytes,
                headers=headers,
                timeout=http_timeout,
            )
            if resp.status_code == 409 and not send_full_input:
                # Worker restarted or cache evicted -> resend immediately with full input attached
                with self._lock:
                    n = self._nodes.get(node_name)
                    if n is not None:
                        n.cached_input_hashes.discard(input_hash)
                continue
            if resp.status_code in (408, 499):
                raise TimeoutError(f"worker cancelled/expired ({resp.status_code})")
            resp.raise_for_status()
            if input_hash and send_full_input:
                with self._lock:
                    n = self._nodes.get(node_name)
                    if n is not None:
                        if len(n.cached_input_hashes) >= 64:
                            n.cached_input_hashes.clear()
                        n.cached_input_hashes.add(input_hash)
            return resp.json()
        raise RuntimeError("input cache retry exhausted")

    def dispatch_one(self, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._total_dispatched += 1

        run_id_raw = payload.get("run_id")
        run_id = str(run_id_raw) if run_id_raw else None
        if self._is_run_cancelled(run_id):
            raise TimeoutError(f"run '{run_id}' cancelled")

        max_wall_raw = payload.get("max_wall_sec")
        job_deadline = (time.monotonic() + float(max_wall_raw)) if max_wall_raw is not None else None
        if job_deadline is not None and (job_deadline - time.monotonic()) < 1.2:
            raise TimeoutError("deadline exceeded before node acquire")

        input_hash = ""
        if "input" in payload and payload["input"] is not None:
            inp_raw = json.dumps(payload["input"], separators=(",", ":"), sort_keys=False).encode("utf-8")
            input_hash = hashlib.sha256(inp_raw).hexdigest()[:24]

        req_time_sec = max(0.3, float(payload.get("time_sec", 5.0)))
        want_threads = max(1, int(payload.get("threads", 1)))
        exclude: set[str] = set()
        max_attempts = 3
        last_err = ""

        for attempt in range(max_attempts):
            if self._is_run_cancelled(run_id):
                raise TimeoutError(f"run '{run_id}' cancelled")
            if job_deadline is not None:
                rem_wall = job_deadline - time.monotonic()
                min_needed = 1.2 if attempt == 0 else 2.5
                if rem_wall < min_needed:
                    last_err = f"deadline tight ({rem_wall:.2f}s remaining)"
                    break
                wait_s = min(20.0 if attempt == 0 else 5.0, max(0.3, rem_wall * 0.35))
            else:
                wait_s = 20.0 if attempt == 0 else 5.0

            picked = self._acquire_best_node(
                want_threads,
                exclude,
                wait_sec=wait_s,
                job_deadline=job_deadline,
                run_id=run_id,
            )
            if picked is None:
                break
            name, url, eff_th, node_margin = picked

            if self._is_run_cancelled(run_id):
                self._release_node(name, eff_th, ok=False, cancelled=True)
                raise TimeoutError(f"run '{run_id}' cancelled")

            if job_deadline is not None:
                rem_wall = job_deadline - time.monotonic()
                if rem_wall < 1.2:
                    self._release_node(name, eff_th, ok=False, cancelled=True)
                    last_err = f"deadline exceeded after acquire ({rem_wall:.2f}s)"
                    break
                eff_time_sec = min(req_time_sec, max(0.4, rem_wall - node_margin))
                http_timeout = httpx.Timeout(
                    connect=min(2.5, max(0.6, rem_wall * 0.25)),
                    read=max(1.2, min(eff_time_sec + node_margin + 4.0, rem_wall + 0.5)),
                    write=min(5.0, max(1.0, rem_wall * 0.30)),
                    pool=min(2.0, max(0.5, rem_wall * 0.20)),
                )
            else:
                eff_time_sec = req_time_sec
                http_timeout = httpx.Timeout(
                    connect=3.0,
                    read=max(25.0, eff_time_sec * 2.5 + 15.0),
                    write=10.0,
                    pool=5.0,
                )

            t0 = time.perf_counter()
            try:
                data = self._post_solve(
                    name,
                    url,
                    payload,
                    eff_th,
                    input_hash,
                    eff_time_sec=eff_time_sec,
                    http_timeout=http_timeout,
                    run_id=run_id,
                )
                elapsed = time.perf_counter() - t0
                self._release_node(name, eff_th, ok=True, solve_sec=elapsed, req_time_sec=eff_time_sec)
                data["worker"] = name
                data["worker_url"] = url
                data["attempts"] = attempt + 1
                return data
            except Exception as e:
                was_cancelled = self._is_run_cancelled(run_id)
                last_err = f"{name}: {e}"
                self._release_node(
                    name,
                    eff_th,
                    ok=False,
                    err_msg=str(e),
                    cancelled=was_cancelled,
                )
                if was_cancelled:
                    raise TimeoutError(f"run '{run_id}' cancelled") from e
                exclude.add(name)
                with self._lock:
                    self._total_retries += 1

        if self._is_run_cancelled(run_id):
            raise TimeoutError(f"run '{run_id}' cancelled")

        # Guarded local coordinator fallback: NEVER exceed job_deadline!
        fb_time_sec = req_time_sec
        fb_timeout: float | None = None
        if job_deadline is not None:
            rem_wall = job_deadline - time.monotonic()
            if rem_wall < 2.0:
                raise TimeoutError(f"deadline exceeded ({rem_wall:.2f}s left); {last_err}")
            fb_time_sec = min(req_time_sec, max(0.5, rem_wall - 1.2))
            fb_timeout = max(1.5, rem_wall)

        with self._lock:
            self._total_local_fallbacks += 1
        job = MarkerJob(
            job_key=str(payload.get("job_key") or "orch_fallback"),
            ratio=payload["ratio"],
            mode=str(payload.get("mode", "free_180")),
            time_sec=fb_time_sec,
            threads=min(want_threads, max(1, os.cpu_count() or 2)),
            seed=int(payload.get("seed", 1)),
            piece_angles=payload.get("piece_angles"),
            locked=payload.get("locked"),
            stitch_blocks=payload.get("stitch_blocks"),
            stale_sec=payload.get("stale_sec"),
            profile=payload.get("profile"),
            symmetry=payload.get("symmetry"),
            min_gap_mm=float(payload.get("min_gap_mm") or 0.0),
            warm_step=payload.get("warm_step"),
            run_id=run_id,
            max_wall_sec=fb_timeout,
        )
        res = run_finals_nest_local(
            json.dumps(payload["input"], separators=(",", ":")),
            job,
            bin_path=self.fallback_bin,
            timeout_sec=fb_timeout,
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
            ovs = sorted(n.ema_overhead_sec for n in online)
            p50_overhead = ovs[len(ovs) // 2] if ovs else 1.0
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
                "p50_overhead_sec": round(p50_overhead, 2),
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
        "p50_overhead_sec": st["p50_overhead_sec"],
    }


@app.get("/status")
def api_status() -> dict[str, Any]:
    return orchestrator.status_snapshot()


_MONITOR_HTML = r"""<!doctype html>
<html lang="vi">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>SPaDe Cluster Monitor (Port 8700)</title>
<style>
  :root{--bg:#0b1020;--card:#121931;--bd:#233056;--txt:#e6ecff;--mut:#8fa0c9;--ok:#22c55e;--warn:#f59e0b;--err:#ef4444;--acc:#38bdf8;}
  *{box-sizing:border-box} body{margin:0;background:var(--bg);color:var(--txt);font:13px/1.45 ui-monospace,SFMono-Regular,Menlo,monospace;padding:18px}
  .top{display:flex;flex-wrap:wrap;gap:12px;align-items:center;justify-content:space-between;margin-bottom:14px}
  h1{margin:0;font-size:16px;letter-spacing:.3px}
  .btn{background:#1b264a;border:1px solid var(--bd);color:var(--txt);padding:5px 10px;border-radius:6px;cursor:pointer;font:inherit;font-size:12px}
  .btn:hover{border-color:var(--acc)}
  .grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:10px;margin-bottom:14px}
  .card{background:var(--card);border:1px solid var(--bd);border-radius:8px;padding:10px 12px}
  .k{color:var(--mut);font-size:11px;text-transform:uppercase}.v{font-size:20px;font-weight:700;margin-top:2px}
  table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--bd);border-radius:8px;overflow:hidden}
  th,td{padding:8px 10px;border-bottom:1px solid #1b2546;text-align:left;white-space:nowrap}
  th{color:var(--mut);font-size:11px;text-transform:uppercase;background:#0f162c}
  .dot{display:inline-block;width:8px;height:8px;border-radius:50%;margin-right:6px}
  .online{background:var(--ok)}.degraded{background:var(--warn)}.offline,.unknown{background:var(--err)}
  .bar{width:110px;height:9px;background:#1e2948;border-radius:5px;overflow:hidden;display:inline-block;vertical-align:middle;margin-right:6px;position:relative}
  .fill{display:block;height:100%;width:0%;border-radius:5px;background:linear-gradient(90deg,#38bdf8,#22c55e);transition:width .55s cubic-bezier(.4,0,.2,1);position:relative;overflow:hidden}
  .fill.mid{background:linear-gradient(90deg,#22c55e,#eab308)}
  .fill.hot{background:linear-gradient(90deg,#f59e0b,#ef4444)}
  .fill.busy::after{content:"";position:absolute;inset:0;background:repeating-linear-gradient(-45deg,rgba(255,255,255,.22) 0 6px,transparent 6px 12px);background-size:24px 24px;animation:flow 1s linear infinite}
  .fill.hot.busy::after{animation-duration:.6s}
  @keyframes flow{from{background-position:0 0}to{background-position:24px 0}}
  .mut{color:var(--mut)} .errbox{margin-top:12px;background:#1f1220;border:1px solid #5c2436;border-radius:8px;padding:10px;font-size:12px;color:#fda4af}
</style>
</head>
<body>
<div class="top">
  <h1>SPaDe Worker Observer · Orchestrator :8700 <span id="stamp" class="mut" style="font-weight:400;font-size:12px"></span></h1>
  <div>
    <button class="btn" id="pauseBtn" onclick="togglePause()">Tạm dừng</button>
    <button class="btn" onclick="tick()">Làm mới</button>
  </div>
</div>
<div class="grid">
  <div class="card"><div class="k">Nodes Online</div><div class="v" id="gNodes">-</div></div>
  <div class="card"><div class="k">Luồng đang chạy</div><div class="v" id="gTh">-</div></div>
  <div class="card"><div class="k">CPU Trung bình</div><div class="v" id="gCpu">-</div></div>
  <div class="card"><div class="k">Đã phân phối</div><div class="v" id="gDisp">-</div></div>
  <div class="card"><div class="k">Retry / Fallback</div><div class="v" id="gErr">-</div></div>
</div>
<table>
  <thead><tr><th>Node</th><th>Trạng thái</th><th>OS</th><th>Prio</th><th>Luồng (Active/Max)</th><th>CPU%</th><th>RAM trống</th><th>RTT</th><th>Done / Fail</th><th>TB/job</th><th>URL</th></tr></thead>
  <tbody id="rows"></tbody>
</table>
<div id="errBox" class="errbox" style="display:none"></div>
<script>
let paused=false;
const rowMap=new Map();
function togglePause(){paused=!paused;document.getElementById('pauseBtn').textContent=paused?'Tiếp tục':'Tạm dừng';}
function pct(a,b){return b>0?Math.min(100,Math.round(a*100/b)):0;}
function barClass(p,active){return 'fill'+(p>=85?' hot':(p>=50?' mid':''))+(active&&p>0?' busy':'');}
function getOrCreateRow(tb,name){
  let tr=rowMap.get(name);
  if(!tr){
    tr=document.createElement('tr');
    tr.innerHTML=
      '<td><b class="c-name"></b></td>'
      +'<td><span class="dot c-dot"></span><span class="c-st"></span></td>'
      +'<td class="mut c-os"></td>'
      +'<td class="c-prio"></td>'
      +'<td><span class="bar"><span class="fill c-tfill"></span></span><span class="c-tnum"></span> <span class="mut c-cpus"></span></td>'
      +'<td><span class="bar" style="width:76px"><span class="fill c-cfill"></span></span><span class="c-cnum"></span></td>'
      +'<td class="c-ram"></td><td class="c-rtt"></td>'
      +'<td><span class="c-done"></span> / <span class="c-fail"></span></td>'
      +'<td class="c-avg"></td>'
      +'<td class="mut c-url"></td>';
    tr.querySelector('.c-name').textContent=name;
    tb.appendChild(tr);
    rowMap.set(name,tr);
  }
  return tr;
}
async function tick(){
  try{
    const r=await fetch('/status',{cache:'no-store'}); const d=await r.json();
    document.getElementById('stamp').textContent='· '+new Date().toLocaleTimeString()+' (uptime '+Math.round(d.uptime_sec)+'s)';
    document.getElementById('gNodes').textContent=d.online_nodes+' / '+d.total_nodes;
    document.getElementById('gTh').textContent=d.total_inflight_threads+' / '+d.total_max_threads+' T';
    document.getElementById('gCpu').textContent=d.avg_cpu_pct.toFixed(1)+'%';
    document.getElementById('gDisp').textContent=d.total_dispatched;
    document.getElementById('gErr').textContent=d.total_retries+' / '+d.total_local_fallbacks;
    const tb=document.getElementById('rows');
    const seen=new Set();
    for(const n of d.nodes){
      seen.add(n.name);
      const tr=getOrCreateRow(tb,n.name);
      const tp=pct(n.inflight_threads,n.max_threads), cp=Math.min(100,Math.round(n.cpu_pct));
      const ram=n.ram_total_mb?Math.round(n.ram_free_mb/1024*10)/10+' / '+Math.round(n.ram_total_mb/1024*10)/10+' GB':'-';
      const rtt=n.latency_ms>0?n.latency_ms.toFixed(1)+'ms':'-';
      tr.querySelector('.c-dot').className='dot '+n.status;
      tr.querySelector('.c-st').textContent=n.status;
      tr.querySelector('.c-os').textContent=n.os;
      tr.querySelector('.c-prio').textContent=n.priority;
      const tf=tr.querySelector('.c-tfill');
      tf.className=barClass(tp,n.inflight_threads>0)+' c-tfill';
      tf.style.width=tp+'%';
      tr.querySelector('.c-tnum').textContent=n.inflight_threads+'/'+n.max_threads;
      tr.querySelector('.c-cpus').textContent='('+n.cpus+'c)';
      const cf=tr.querySelector('.c-cfill');
      cf.className=barClass(cp,cp>=15)+' c-cfill';
      cf.style.width=cp+'%';
      tr.querySelector('.c-cnum').textContent=n.cpu_pct.toFixed(1)+'%';
      tr.querySelector('.c-ram').textContent=ram;
      tr.querySelector('.c-rtt').textContent=rtt;
      tr.querySelector('.c-done').textContent=n.completed_jobs;
      const fe=tr.querySelector('.c-fail');
      fe.textContent=n.failed_jobs;
      fe.style.color=n.failed_jobs?'#ef4444':'#8fa0c9';
      tr.querySelector('.c-avg').textContent=n.avg_solve_sec?n.avg_solve_sec.toFixed(1)+'s':'-';
      tr.querySelector('.c-url').textContent=n.url;
    }
    for(const [k,tr] of rowMap.entries()){
      if(!seen.has(k)){tr.remove();rowMap.delete(k);}
    }
    const eb=document.getElementById('errBox');
    if(d.recent_errors&&d.recent_errors.length){eb.style.display='block';eb.innerHTML='<b>Recent Errors:</b><br>'+d.recent_errors.slice(-5).join('<br>');}
    else{eb.style.display='none';}
  }catch(e){document.getElementById('stamp').textContent='· Mất kết nối Orchestrator';}
}
tick();
setInterval(()=>{if(!paused)tick();},1500);
</script>
</body>
</html>"""


@app.get("/monitor", response_class=HTMLResponse)
def api_monitor() -> HTMLResponse:
    """Standalone zero-overhead Worker Observer page hosted on Orchestrator (:8700/monitor)."""
    return HTMLResponse(content=_MONITOR_HTML)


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


@app.post("/cancel")
async def api_cancel(request: Request) -> dict[str, Any]:
    body = await request.json()
    run_id = str(body.get("run_id") or "") if isinstance(body, dict) else ""
    if not run_id:
        raise HTTPException(status_code=400, detail="Cần truyền 'run_id'.")
    loop = asyncio.get_running_loop()
    return await loop.run_in_executor(_API_EXECUTOR, orchestrator.cancel_run, run_id)


@app.post("/dispatch")
async def api_dispatch(request: Request) -> dict[str, Any]:
    body = await request.json()
    if not isinstance(body, dict) or "input" not in body or "ratio" not in body:
        raise HTTPException(status_code=400, detail="Cần truyền 'input' và 'ratio'.")
    loop = asyncio.get_running_loop()
    try:
        return await loop.run_in_executor(_API_EXECUTOR, orchestrator.dispatch_one, body)
    except TimeoutError as te:
        raise HTTPException(status_code=408, detail=str(te))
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
