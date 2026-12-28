#!/usr/bin/env python3
"""Functional test (3 modes, piece-angles lock, manual locked-piece re-nest)
+ 11-dataset benchmark for finals-nest, independently verified by validator.py."""
from __future__ import annotations

import glob
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time

from validator import validate_cutting_plan

REPO_ROOT = Path(__file__).resolve().parent
BIN = str(
    REPO_ROOT
    / "solver"
    / "target"
    / "release"
    / ("finals-nest.exe" if os.name == "nt" else "finals-nest")
)
DATASET_DIR = str(REPO_ROOT / "data" / "dataset-FinalHackathon-main")


def run_nest(
    inp_path: str,
    ratio: dict[str, int],
    mode: str = "free_180",
    time_sec: float = 5.0,
    threads: int = 4,
    seed: int = 1,
    piece_angles: dict[str, int] | None = None,
    locked: list[dict] | None = None,
) -> tuple[dict, dict, dict]:
    inp = json.loads(open(inp_path, encoding="utf-8").read())
    with tempfile.TemporaryDirectory() as td:
        out_p = os.path.join(td, "out.json")
        cmd = [
            BIN, inp_path,
            "--ratio", json.dumps(ratio),
            "--mode", mode,
            "--time", str(time_sec),
            "--threads", str(threads),
            "--seed", str(seed),
            "--out", out_p,
        ]
        if piece_angles:
            cmd += ["--piece-angles", json.dumps(piece_angles)]
        if locked:
            lk_p = os.path.join(td, "locked.json")
            open(lk_p, "w", encoding="utf-8").write(json.dumps(locked))
            cmd += ["--locked", lk_p]
        proc = subprocess.run(cmd, capture_output=True, text=True, check=True)
        telem = json.loads(proc.stdout.strip().splitlines()[-1])
        out = json.loads(open(out_p, encoding="utf-8").read())
        val = validate_cutting_plan(
            inp, out, mode=mode, piece_angles=piece_angles, check_order=False,
        )
        return telem, out, val


def test_modes_and_locks() -> None:
    sample = os.path.join(DATASET_DIR, "228.json")
    inp = json.loads(open(sample, encoding="utf-8").read())
    ratio = {"S": 1, "M": 1, "L": 1, "XL": 1}

    print("=== 1. Functional tests on 228.json (4-size marker, 4 sets) ===")
    for mode in ("all_one_way", "set_one_way", "free_180"):
        telem, out, val = run_nest(sample, ratio, mode=mode, time_sec=3.0, threads=4)
        assert val["valid"], f"mode={mode} INVALID: {val['errors'][:5]}"
        print(
            f"  mode={mode:<12} VALID  len={telem['length_mm']:7.1f}mm  "
            f"util={telem['util_pct']:6.2f}%  lp2_gain={telem['squeezed_mm']:+6.1f}mm  "
            f"viol={telem['max_viol_mm']:.5f}mm  t={telem['sec']:.2f}s"
        )

    # Test per-piece angle lock in free_180
    first_id = inp["pieces"][0]["id"]
    pa = {first_id: 180}
    telem, out, val = run_nest(sample, ratio, mode="free_180", time_sec=2.0, threads=2, piece_angles=pa)
    assert val["valid"], f"piece_angles lock INVALID: {val['errors'][:5]}"
    print(f"  piece_angles={pa} VALID  util={telem['util_pct']:.2f}%  t={telem['sec']:.2f}s")

    # Test manual locked-piece re-nest (lock 2 pieces from previous valid output, re-nest rest!)
    locked = [
        {k: out["placements"][i][k] for k in ("set_id", "size", "piece_id", "vertices")}
        for i in (0, 1)
    ]
    telem2, out2, val2 = run_nest(sample, ratio, mode="free_180", time_sec=2.5, threads=2, locked=locked)
    assert val2["valid"], f"manual lock re-nest INVALID: {val2['errors'][:5]}"
    # Verify locked pieces did not move!
    for lk in locked:
        matched = any(
            p["set_id"] == lk["set_id"]
            and p["size"] == lk["size"]
            and p["piece_id"] == lk["piece_id"]
            and max(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(p["vertices"], lk["vertices"])) < 1e-3
            for p in out2["placements"]
        )
        assert matched, f"Locked piece {lk['size']}:{lk['piece_id']} moved during re-nest!"
    print(f"  manual lock (2 pieces frozen) VALID & exact bit-locked! util={telem2['util_pct']:.2f}%  t={telem2['sec']:.2f}s")


def bench_all_11() -> None:
    files = sorted(glob.glob(os.path.join(DATASET_DIR, "*.json")))
    print("\n=== 2. Benchmark across all 11 official datasets (free_180, 1 set/size [dev3: 4 sets], 5s, 4 threads) ===")
    print(f"{'Dataset':<24} {'W':>4} {'Pcs':>4} {'Sprw%':>7} {'Final%':>7} {'LP2 mm':>8} {'Len m':>7} {'Viol':>7} {'Sec':>5} {'Val'}")
    print("-" * 92)
    tot_piece_area = 0.0
    tot_fabric_area = 0.0
    tot_sec = 0.0
    valid_cnt = 0
    for path in files:
        name = os.path.basename(path)
        inp = json.loads(open(path, encoding="utf-8").read())
        sizes = [sz for sz, q in inp["order"].items() if q > 0]
        # Realistic 4-set marker: 1 set per size (or 4 sets for single-size dev3)
        ratio = {sz: (4 if len(sizes) == 1 else 1) for sz in sizes}
        telem, out, val = run_nest(path, ratio, mode="free_180", time_sec=5.0, threads=4)
        ok = val["valid"]
        if ok:
            valid_cnt += 1
        sprw_util = (telem["piece_area_mm2"] / (telem["sparrow_len_mm"] * telem["w_fabric"])) * 100.0
        tot_piece_area += telem["piece_area_mm2"]
        tot_fabric_area += telem["length_mm"] * telem["w_fabric"]
        tot_sec += telem["sec"]
        print(
            f"{name:<24} {int(telem['w_fabric']):>4} {telem['n_pieces']:>4} "
            f"{sprw_util:6.2f}% {telem['util_pct']:6.2f}% {telem['squeezed_mm']:+7.1f} "
            f"{telem['length_mm']/1000.0:7.3f} {telem['max_viol_mm']:7.4f} {telem['sec']:5.2f} "
            f"{'PASS' if ok else 'FAIL: ' + str(val['errors'][:2])}"
        )
    comb = (tot_piece_area / tot_fabric_area) * 100.0 if tot_fabric_area > 0 else 0.0
    print("-" * 92)
    print(f"SUMMARY: {valid_cnt}/{len(files)} VALID | Combined Util = {comb:.2f}% | Total wall = {tot_sec:.1f}s")
    assert valid_cnt == len(files), "Some datasets failed validator!"


if __name__ == "__main__":
    test_modes_and_locks()
    bench_all_11()
