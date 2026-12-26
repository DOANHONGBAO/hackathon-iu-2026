#!/usr/bin/env python3
"""Run the planner again and again with new seeds, keep every layout, and choose the best plan after every round.

    python manh_nhat/run.py data/dataset-FinalHackathon-main --width 1500=1450 --max-plies 80 --max-table-len 8000 --minutes 60

Stop it at any time (Ctrl+C): OUT/phuong_an always holds the best valid plans so far. Run the same command again to go on.
On several machines, give each its own --machine number, copy their OUT/kho folders into one place and run pool.py on them.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("data", help="folder of official input files")
    a.add_argument("--out", default="ket_qua_chay")
    a.add_argument("--minutes", type=float, default=60, help="total time; 0 only chooses from --also and earlier rounds")
    a.add_argument("--first", type=float, default=60, help="seconds per file in the first round")
    a.add_argument("--then", type=float, default=240, help="seconds per file in later rounds")
    a.add_argument("--machine", type=int, default=1, help="a different number on every machine, so that no seed is used twice")
    a.add_argument("--width", action="append", default=[], metavar="OLD=NEW", help="use NEW mm for files whose W is OLD")
    a.add_argument("--mode", default="free_180", choices=("free_180", "set_one_way", "all_one_way"))
    a.add_argument("--max-sets", type=int)
    a.add_argument("--max-plies", type=int)
    a.add_argument("--max-table-len", type=float, help="mm")
    a.add_argument("--cores", type=int, default=os.cpu_count() or 4)
    a.add_argument("--also", action="append", default=[], help="another folder of layouts to choose from, e.g. manh_nhat/kho")
    o = a.parse_args()
    t0 = time.time()
    left = lambda: o.minutes * 60 - (time.time() - t0)  # noqa: E731
    dirs = {k: os.path.join(o.out, k) for k in ("de_bai", "kho", "phuong_an", "tung_luot")}
    for d in dirs.values():
        os.makedirs(d, exist_ok=True)
    width = {float(x.split("=")[0]): float(x.split("=")[1]) for x in o.width}
    files = []
    for f in sorted(glob.glob(os.path.join(o.data, "*.json"))):
        with open(f, encoding="utf-8") as h:
            inp = json.load(h)
        w = width.get(float(inp["W"]), inp["W"])
        inp["W"] = int(w) if w == int(w) else w
        files.append(os.path.join(dirs["de_bai"], os.path.basename(f)))
        with open(files[-1], "w", encoding="utf-8") as h:
            json.dump(inp, h)
    if not files:
        sys.exit(f"no input files in {o.data}")
    limits = ["--mode", o.mode]
    for k, v in (("--max-sets", o.max_sets), ("--max-plies", o.max_plies), ("--max-table-len", o.max_table_len)):
        if v is not None:
            limits += [k, str(v)]
    state = os.path.join(o.out, f"vong_may_{o.machine}.txt")
    done = int(open(state).read()) if os.path.exists(state) else 0
    choose = [sys.executable, os.path.join(HERE, "pool.py"), dirs["de_bai"], dirs["kho"], *o.also, "--out-dir", dirs["phuong_an"], *limits]
    if o.also or done:  # a first answer from the layouts that are already there
        subprocess.run(choose, check=True)
    try:
        while left() > 15:
            seed = o.machine * 1000 + done + 1
            # share what is left of the time when the round no longer fits
            per_file = min(o.first if done == 0 else o.then, (left() - 5) / len(files))
            if per_file < 10:
                break
            print(f"--- round {done + 1}, seed {seed}, {per_file:.0f} s per file, {left() / 60:.0f} min left", flush=True)
            subprocess.run([sys.executable, os.path.join(HERE, "short_mix.py"), *files, "--time", f"{per_file:.0f}", "--seed", str(seed),
                            "--cores", str(o.cores), "--pool", dirs["kho"], "--out-dir", dirs["tung_luot"], *limits], check=True)
            done += 1
            with open(state, "w") as h:
                h.write(str(done))
            subprocess.run(choose, check=True)
    except KeyboardInterrupt:
        print("stopped; choosing from what is there")
        subprocess.run(choose, check=False)


if __name__ == "__main__":
    main()
