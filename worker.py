#!/usr/bin/env python3
"""Lightweight zero-dependency HTTP worker daemon for remote cluster nodes
(worker-7, msi/WSL, worker-5/WSL, static). Receives marker nesting jobs via POST /solve
and executes local `finals-nest` binary."""
from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import socket

from executor import DEFAULT_BIN, MarkerJob, run_finals_nest_local


def make_handler(bin_path: str, slots: int, threads_per_slot: int):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            pass

        def _send_json(self, code: int, obj: dict) -> None:
            body = json.dumps(obj, separators=(",", ":")).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/health":
                self._send_json(200, {
                    "ok": True,
                    "host": socket.gethostname(),
                    "cpus": os.cpu_count() or 4,
                    "slots": slots,
                    "threads_per_slot": threads_per_slot,
                    "bin": os.path.exists(bin_path),
                })
                return
            self._send_json(404, {"error": "not found"})

        def do_POST(self) -> None:
            if self.path != "/solve":
                self._send_json(404, {"error": "not found"})
                return
            try:
                n = int(self.headers.get("Content-Length", "0"))
                req = json.loads(self.rfile.read(n).decode("utf-8"))
                job = MarkerJob(
                    job_key="remote",
                    ratio=req["ratio"],
                    mode=req.get("mode", "free_180"),
                    time_sec=float(req.get("time_sec", 5.0)),
                    threads=int(req.get("threads", threads_per_slot)),
                    seed=int(req.get("seed", 1)),
                    piece_angles=req.get("piece_angles"),
                    locked=req.get("locked"),
                    stitch_blocks=req.get("stitch_blocks"),
                    stale_sec=req.get("stale_sec"),
                    profile=req.get("profile"),
                    symmetry=req.get("symmetry"),
                    min_gap_mm=float(req.get("min_gap_mm") or 0.0),
                    warm_step=req.get("warm_step"),
                )
                res = run_finals_nest_local(
                    json.dumps(req["input"], separators=(",", ":")),
                    job,
                    bin_path=bin_path,
                )
                self._send_json(200, {
                    "placements": res.placements,
                    "length_mm": res.length_mm,
                    "util_pct": res.util_pct,
                    "piece_area_mm2": res.piece_area_mm2,
                    "sparrow_len_mm": res.sparrow_len_mm,
                    "squeezed_mm": res.squeezed_mm,
                    "max_viol_mm": res.max_viol_mm,
                    "sec": res.sec,
                })
            except Exception as e:
                self._send_json(500, {"error": str(e)})

    return Handler


def main() -> None:
    p = argparse.ArgumentParser(description="Finals remote marker nesting worker")
    p.add_argument("--host", default="0.0.0.0")
    p.add_argument("--port", type=int, default=8765)
    p.add_argument("--bin", default=DEFAULT_BIN)
    p.add_argument("--slots", type=int, default=2)
    p.add_argument("--threads-per-slot", type=int, default=4)
    a = p.parse_args()

    srv = ThreadingHTTPServer((a.host, a.port), make_handler(a.bin, a.slots, a.threads_per_slot))
    print(
        f"[worker] listening on {a.host}:{a.port} (slots={a.slots}, "
        f"threads/slot={a.threads_per_slot}, bin={a.bin})",
        flush=True,
    )
    srv.serve_forever()


if __name__ == "__main__":
    main()
