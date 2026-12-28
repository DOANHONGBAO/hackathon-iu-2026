#!/usr/bin/env python3
"""Short-mix planner: nest many short size mixes with `finals-nest`, let the order decide
which mixes deserve more time, then pick markers and plies with a MILP.

    python manh_nhat/short_mix.py DATA [DATA ...] --time 60 [--pool POOL]

DATA is an official input JSON or a folder of them. See README.md in this folder.
"""
from __future__ import annotations

import argparse
import glob
import itertools
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, linprog, milp

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from validator import aggregate_multi_dataset, validate_cutting_plan  # noqa: E402

DEFAULT_BIN = os.path.join(ROOT, "solver", "target", "release", "finals-nest" + (".exe" if os.name == "nt" else ""))
MODES = {"per_set_one_way": "set_one_way"}  # the web app's name for the same mode


class Infeasible(ValueError):
    """The entered limits leave no way to cut the order."""


TEMPLATE_TURN = 1  # which of every three long runs starts from a good layout of another mix
SOLVER_ARGS = ["--profile", "fast_fail", "--symmetry", "on"]
KEYS = ("set_id", "size", "piece_id", "vertices")


def nest(binary, path, sizes, mix, seconds, seed, blocks, mode, dressed=False):
    """Nest one marker on one thread. Returns (length_mm, placements), or None if it failed."""
    with tempfile.TemporaryDirectory() as td:
        out = os.path.join(td, "out.json")
        ratio = {s: n for s, n in zip(sizes, mix) if n}
        cmd = [binary, path, "--ratio", json.dumps(ratio), "--mode", mode, "--time", f"{seconds:.2f}",
               "--threads", "1", "--seed", str(seed), "--out", out, *SOLVER_ARGS]
        if blocks:  # warm start from one layout, or from two layouts side by side
            files = []
            for i, b in enumerate(blocks):
                files.append(os.path.join(td, f"b{i}.json"))
                with open(files[-1], "w") as f:
                    json.dump({"placements": b}, f)
            cmd += ["--stitch", ",".join(files), "--warm-step", "0.01" if dressed else "0.0015"]
        p = subprocess.run(cmd, capture_output=True, text=True)
        if p.returncode:
            return None
        info = json.loads(p.stdout.splitlines()[-1])
        if not info["valid_exact"]:
            return None
        with open(out) as f:
            return info["length_mm"], json.load(f)["placements"]


def dress(layout, shapes, sizes, src, dst, width):
    """A layout of mix `src` turned into a start for mix `dst` (same number of sets): every piece is replaced by
    its counterpart in another size, same centre, same 0/180 turn. Overlaps are left to the solver."""
    old = {p["set_id"]: p["size"] for p in layout}
    want = [s for s, k in zip(sizes, dst) for _ in range(k)]
    new = {}
    for i, s in sorted(old.items(), key=lambda x: sizes.index(x[1])):
        if s in want:
            new[i] = s
            want.remove(s)
    for i in sorted((i for i in old if i not in new), key=lambda i: sizes.index(old[i])):
        new[i] = want.pop(0)
    grow = 1.08 * sum(polygon_area(shapes[new[p["set_id"]], p["piece_id"]]) for p in layout) / sum(polygon_area(p["vertices"]) for p in layout)
    out = []
    for p in layout:
        v, o = np.array(p["vertices"]), shapes[p["size"], p["piece_id"]]
        same = np.ptp(v - o, axis=0).max() <= np.ptp(v + o, axis=0).max()
        n = shapes[new[p["set_id"]], p["piece_id"]] * (1 if same else -1)
        half, mid = np.ptp(n, axis=0) / 2, (v.min(0) + v.max(0)) / 2
        at = [max(half[0], mid[0] * grow), min(max(mid[1], half[1]), width - half[1])]
        out.append({"set_id": p["set_id"], "size": new[p["set_id"]], "piece_id": p["piece_id"],
                    "vertices": (n - (n.min(0) + n.max(0)) / 2 + at).tolist()})
    return out


def polygon_area(v):
    return abs(sum(v[i][0] * v[i - 1][1] - v[i][1] * v[i - 1][0] for i in range(len(v)))) / 2


def choose_plan(best, order, marker_penalty_mm, refine, seconds=5, keep=45):
    """MILP: whole plies per mix, exact order, least fabric.

    Only the `keep` most promising mixes (by LP price) and the one-set mixes go in, which keeps it fast."""
    mixes = list(best)
    if len(mixes) > keep:
        lp = linprog([best[m][0] for m in mixes], A_eq=np.array(mixes).T, b_eq=order, method="highs")
        if lp.status == 0:
            price = lp.eqlin.marginals
            mixes.sort(key=lambda m: (sum(m) > 1, best[m][0] / max(float(np.dot(price, m)), 1e-9)))
            mixes = mixes[:keep]
    k, d = len(mixes), len(order)
    length = np.array([best[m][0] for m in mixes])
    cap = np.array([min(order[i] // m[i] for i in range(d) if m[i]) for m in mixes], float)
    cons = [
        LinearConstraint(np.hstack([np.array(mixes).T, np.zeros((d, k))]), order, order),
        LinearConstraint(np.hstack([np.eye(k), -np.diag(cap)]), -np.inf, 0),
    ]
    kw = dict(integrality=np.ones(2 * k), bounds=Bounds(0, np.r_[cap, np.ones(k)]))
    r = milp(np.r_[length, np.full(k, marker_penalty_mm)], constraints=cons, options=dict(time_limit=seconds, mip_rel_gap=1e-6), **kw)
    if r.x is None:
        raise RuntimeError("no exact plan from the nested mixes")
    if refine:  # fewest markers among plans within 0.05% of the least fabric
        fabric = float(length @ r.x[:k])
        cons.append(LinearConstraint(np.r_[length, np.zeros(k)], -np.inf, fabric * 1.0005))
        r2 = milp(np.r_[length / fabric * 0.01, np.ones(k)], constraints=cons, options=dict(time_limit=seconds), **kw)
        r = r2 if r2.x is not None else r
    return [(m, int(round(x))) for m, x in zip(mixes, r.x[:k]) if round(x) > 0]


def solve(path, budget, *, binary=DEFAULT_BIN, mode="free_180", seed=1, cores=4,
          max_sets=None, max_plies=None, max_table_length=None,
          max_pieces=130, marker_penalty_mm=2.0, refine=True, final_from=0.55, pool_dir=None):
    """max_sets, max_plies and max_table_length (mm) are hard limits; None lets the planner choose."""
    t0 = time.time()
    left = lambda: budget - (time.time() - t0)  # noqa: E731
    with open(path, encoding="utf-8") as f:
        inp = json.load(f)
    demand = {s: q for s, q in inp["order"].items() if q > 0}
    known = [s for s in ("S", "M", "L", "XL") if s in demand]
    sizes = known + [s for s in demand if s not in known]
    d, order = len(sizes), np.array([demand[s] for s in sizes])
    pieces = np.array([sum(p["quantity"] for p in inp["pieces"] if p["size"] == s) for s in sizes])
    # One size: only the marker length can vary, so allow long markers.
    auto_sets = 24 if d == 1 else 6
    max_sets = auto_sets if max_sets is None else min(max_sets, auto_sets)
    limit = float("inf") if max_table_length is None else float(max_table_length)
    set_mm = np.array([sum(polygon_area(p["vertices"]) * p["quantity"] for p in inp["pieces"] if p["size"] == s)
                       for s in sizes]) / inp["W"]
    for i, s in enumerate(sizes):
        longest = max(max(x for x, _ in p["vertices"]) - min(x for x, _ in p["vertices"])
                      for p in inp["pieces"] if p["size"] == s)
        if max(longest, set_mm[i]) > limit + 0.01:
            raise Infeasible(f"one set of size {s} cannot fit a table of {limit:g} mm")
    mixes = [m for m in itertools.product(range(max_sets + 1), repeat=d)
             if 0 < sum(m) <= max_sets and (np.dot(m, pieces) <= max_pieces or sum(m) == 1)
             and all(np.array(m) <= order) and np.dot(m, set_mm) <= limit]

    best, runs, busy, deep = {}, {}, set(), {}
    gain, probes = {}, {}  # set count -> how much shorter than its parts a fresh longer marker came out
    fits = lambda m: best[m][0] <= limit + 0.005  # noqa: E731

    def parts(m):
        """Cheapest pair of nested mixes that add up to m: (length, a, b)."""
        found = []
        for a in best:
            b = tuple(x - y for x, y in zip(m, a))
            if min(b) >= 0 and b in best:
                found.append((best[a][0] + best[b][0], a, b))
        return min(found, default=None)

    # Phase 1: every mix of up to 3 sets once (one-set mixes first, so an exact plan always exists).
    queue = sorted((m for m in mixes if sum(m) <= (24 if d == 1 else 3 if d <= 4 else 2)), key=lambda m: (sum(m), m))
    ones = [m for m in queue if sum(m) == 1]
    if d > 1 and (1,) * d in mixes:
        queue.append((1,) * d)
    base_t = min(6.0, max(1.2, (0.30 if refine else 0.35) * budget * cores / len(queue)))

    symmetric = mode != "all_one_way"
    kind = lambda m: (sum(m), symmetric and all(x % 2 == 0 for x in m))  # noqa: E731
    probing = lambda m: d >= 5 or kind(m)[1]  # noqa: E731

    def unseen_hope(m):
        """What a first run of a k-set mix may save against its parts, learnt from the longer mixes already nested."""
        k = kind(m)
        if not probing(m):
            return 0.008
        every = [g for v in gain.values() for g in v]
        if len(every) < 2:  # two first probes, then go by what longer mixes gained in this file
            return 0.03 if sum(probes.values()) < 2 else 0.008
        seen = gain.get(k, [])
        return max(0.004, min(0.05, float(np.mean(seen or every)) + 0.004))

    def next_job():
        if queue:
            m = queue.pop(0)
            return m, base_t * max(0.5, min(1.6, np.dot(m, pieces) / 45)), None
        # Phase 2: LP prices say what one garment of each size is worth in mm of fabric.
        # Run the mix whose length is lowest against that value, minus the gain another run may bring.
        short = [m for m in ones if m not in busy and not (m in best and fits(m))]
        if short:  # a single set is still longer than the table: keep squeezing it
            m = min(short, key=lambda m: runs.get(m, 0))
            t = min(left() - 0.3, base_t * (2 + runs.get(m, 0)))
            return (m, t, [best[m][1]] if m in best and runs[m] % 2 else None) if t >= 1.2 else None
        done = [m for m in best if fits(m)]
        if not done:
            return None
        lp = linprog([best[m][0] for m in done], A_eq=np.array(done).T, b_eq=order, method="highs")
        if lp.status:
            return None
        price, choice = lp.eqlin.marginals, None
        if refine and time.time() - t0 > final_from * budget:
            # Phase 3: long runs, mostly fresh starts, only for the mixes the plan rests on.
            rest = [m for m in done if m not in busy]
            if rest:
                value = {m: float(np.dot(price, m)) for m in rest}
                m = min(rest, key=lambda m: ((best[m][0] - value[m]) / value[m] + 0.0025 * deep.get(m, 0), m))
                deep[m] = deep.get(m, 0) + 1
                t = min(left() - 0.3, max(5.0, 0.13 * budget) * max(0.6, min(1.5, np.dot(m, pieces) / 60)))
                if t < 1.2:
                    return None
                start = template(m) if deep[m] % 3 == TEMPLATE_TURN else None
                return (m, t, [start], True) if start else (m, t, [best[m][1]] if deep[m] % 3 == 0 else None)
        for m in mixes:
            if m in busy:
                continue
            n = runs.get(m, 0)
            if m in best:
                length, hope = best[m][0], 0.02 / (1 + n) ** 0.6
            else:
                p = parts(m)
                if p is None:
                    continue
                length, hope = p[0], (unseen_hope(m) if refine else 0.022 / (1 + n) ** 0.6)
            if length * 0.97 > limit:  # too long to be squeezed onto the table
                continue
            worth = float(np.dot(price, m))
            score = (length - worth) / max(worth, 1.0) - hope
            if choice is None or (score, m) < choice:
                choice = (score, m)
        if choice is None:
            return None
        m = choice[1]
        n = runs.get(m, 0)
        t = min(left() - 0.3, max(2.0, base_t * 1.3) * max(0.6, np.dot(m, pieces) / 50) * (1 + 0.35 * n))
        if t < 1.2:
            return None
        if m in best:  # continue from the best layout; every third run starts afresh
            return m, t, [best[m][1]] if n % 3 else None
        p = parts(m)
        if probing(m):
            k = kind(m)
            probes[k] = probes.get(k, 0) + 1
            expected[m] = p[0]
            return m, t, None
        return m, t, [best[p[1]][1], best[p[2]][1]]

    shapes = {(p["size"], p["id"]): np.array(p["vertices"], float) for p in inp["pieces"]}
    kinds = {s: sorted((p["id"], p["quantity"]) for p in inp["pieces"] if p["size"] == s) for s in sizes}
    can_dress = d > 1 and mode == "free_180" and all(kinds[s] == kinds[sizes[0]] for s in sizes)
    worn = set()

    def template(m):
        """The densest nested mix with as many sets, minus a little for every set that has to change size."""
        if not can_dress or sum(m) < 2:
            return None
        found = []
        for q in best:
            if q != m and sum(q) == sum(m) and (m, q, best[q][0]) not in worn:
                far = sum(abs(a - b) for a, b in zip(q, m)) / 2
                found.append((np.dot(q, set_mm) / best[q][0] - 0.004 * far, q))
        if not found:
            return None
        q = max(found)[1]
        worn.add((m, q, best[q][0]))
        return dress(best[q][1], shapes, sizes, q, m, inp["W"])

    jobs, count = {}, 0
    expected = {}
    with ThreadPoolExecutor(cores) as pool:
        while True:
            while len(jobs) < cores and left() > 1.6:
                job = next_job()
                if job is None:
                    break
                m, t, blocks, *dressed = job
                count += 1
                busy.add(m)
                jobs[pool.submit(nest, binary, path, sizes, m, t, seed * 1000 + count, blocks, MODES.get(mode, mode), bool(dressed))] = m
            if not jobs:
                break
            for f in wait(jobs, return_when=FIRST_COMPLETED)[0]:
                m, res = jobs.pop(f), f.result()
                busy.discard(m)
                runs[m] = runs.get(m, 0) + 1
                if res and m in expected:
                    e = expected.pop(m)
                    gain.setdefault(kind(m), []).append((e - res[0]) / e)
                if res and (m not in best or res[0] < best[m][0]):
                    best[m] = res

    if pool_dir:  # keep every layout, also those the plan does not use: pool.py combines them across runs
        os.makedirs(pool_dir, exist_ok=True)
        name = os.path.splitext(os.path.basename(path))[0]
        data = {"dataset": name, "mode": MODES.get(mode, mode), "sizes": sizes, "layouts": [
            {"mix": m, "length_mm": r[0], "placements": [{k: p[k] for k in KEYS} for p in r[1]]} for m, r in best.items()]}
        with open(os.path.join(pool_dir, f"{name}__{MODES.get(mode, mode)}__seed{seed}_{int(time.time())}_{os.getpid()}.json"), "w") as f:
            json.dump(data, f)
    best = {m: r for m, r in best.items() if fits(m)}
    if any(m not in best for m in ones):
        raise Infeasible(f"no layout found that puts one set of every size on a table of {limit:g} mm")
    out = {"markers": [], "placements": []}
    for mid, (m, plies) in enumerate(choose_plan(best, order, marker_penalty_mm, refine), 1):
        cap = max_plies or plies
        spreads = [cap] * (plies // cap) + ([plies % cap] if plies % cap else [])
        out["markers"].append({"marker_id": mid, "spreads": spreads})
        out["placements"] += [{"marker_id": mid, **{k: p[k] for k in KEYS}} for p in best[m][1]]
    return inp, out, time.time() - t0, count, len(best)


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("data", nargs="+")
    a.add_argument("--time", type=float, default=60, help="seconds per input file")
    a.add_argument("--first-version", action="store_true", help="the settings of the first test, for comparison")
    a.add_argument("--pool", help="folder that collects every layout, for pool.py")
    a.add_argument("--mode", default="free_180", choices=("free_180", "set_one_way", "all_one_way"))
    a.add_argument("--max-sets", type=int)
    a.add_argument("--max-plies", type=int)
    a.add_argument("--max-table-len", type=float, help="mm")
    a.add_argument("--cores", type=int, default=os.cpu_count() or 4)
    a.add_argument("--seed", type=int, default=1)
    a.add_argument("--bin", default=DEFAULT_BIN)
    a.add_argument("--out-dir", default="short_mix_out")
    o = a.parse_args()
    files = sorted(f for x in o.data for f in (glob.glob(os.path.join(x, "*.json")) if os.path.isdir(x) else [x]))
    os.makedirs(o.out_dir, exist_ok=True)
    results = []
    for path in files:
        inp, out, sec, count, n_mix = solve(path, o.time - 1.5, binary=o.bin, mode=o.mode, seed=o.seed, cores=o.cores, refine=not o.first_version, pool_dir=o.pool,
                                            max_sets=o.max_sets, max_plies=o.max_plies, max_table_length=o.max_table_len)
        v = validate_cutting_plan(inp, out, mode=o.mode, elapsed_sec=sec, max_sets=o.max_sets, max_plies=o.max_plies, max_table_len=o.max_table_len)
        results.append(v)
        name, k = os.path.basename(path), v["kpis"]
        with open(os.path.join(o.out_dir, name), "w") as f:
            json.dump(out, f)
        marks = " ; ".join(f"{m['ratio']}x{m['total_plies']} L={m['length_m']:.2f} u={m['util_pct']:.2f}" for m in v["markers_summary"])
        print(f"{name:24} valid={v['valid']} util={k['overall_util_pct']:.2f} fabric={k['total_fabric_m']:.2f}m "
              f"sec={sec:.0f} runs={count} mixes={n_mix} | {marks}", flush=True)
    print(json.dumps(aggregate_multi_dataset(results)))


if __name__ == "__main__":
    main()
