#!/usr/bin/env python3
"""Combine the layouts of many runs: keep the shortest layout of every size mix, then let the MILP choose again.

    python manh_nhat/pool.py DATA_FOLDER SOURCE [SOURCE ...] --out-dir best

A SOURCE is a folder. It may hold files written by short_mix.py --pool, and official result files of any
planner or machine, as long as the file name ends with the dataset name (for example may2_seed3_228.json).
Every plan is checked with validator.py. Limits and direction mode can be given, so a new plan for other
limits takes seconds when the pool already has suitable layouts.
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import os
import sys
from collections import Counter, defaultdict

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from short_mix import KEYS, aggregate_multi_dataset, choose_plan, validate_cutting_plan  # noqa: E402


def unpack(inp, d, x):
    """A layout of a packed pool file: [set, size, piece, turned 180, x, y] per piece."""
    first = {(p["size"], p["id"]): np.array(p["vertices"], float) for p in inp["pieces"]}
    out = []
    for set_id, si, pi, turn, dx, dy in x["poses"]:
        size, pid = d["sizes"][si], d["pieces"][pi]
        v = first[size, pid] * (-1 if turn else 1) + [dx, dy]
        out.append({"set_id": set_id, "size": size, "piece_id": pid, "vertices": v.round(4).tolist()})
    return out


def layouts(path, mode, inp):
    """Yield (count per size, placements) for every layout in a file."""
    with (gzip.open if path.endswith(".gz") else open)(path, "rt", encoding="utf-8") as f:
        d = json.load(f)
    if "pieces" in d and "layouts" in d:
        if d["mode"] == mode and d["W"] == inp["W"]:
            for x in d["layouts"]:
                yield Counter({s: n for s, n in zip(d["sizes"], x["mix"]) if n}), unpack(inp, d, x)
    elif "layouts" in d:
        if d["mode"] == mode:
            for x in d["layouts"]:
                yield Counter({s: n for s, n in zip(d["sizes"], x["mix"]) if n}), x["placements"]
    elif "placements" in d:
        by = defaultdict(list)
        for p in d["placements"]:
            by[p["marker_id"]].append(p)
        for ps in by.values():
            yield Counter({p["set_id"]: p["size"] for p in ps}.values()), ps


def allowed(inp, ps, mode):
    """Angle rules of the two stricter modes (official files do not say which mode they were made for)."""
    if mode == "free_180":
        return True
    first = {(p["size"], p["id"]): p["vertices"] for p in inp["pieces"]}
    turned = defaultdict(set)
    for p in ps:
        a, b = first[p["size"], p["piece_id"]][:2]
        v, w = p["vertices"][:2]
        turned[p["set_id"]].add((w[0] - v[0]) * (b[0] - a[0]) + (w[1] - v[1]) * (b[1] - a[1]) < 0)
    if mode == "set_one_way":
        return all(len(t) == 1 for t in turned.values())
    return all(t == {False} for t in turned.values())


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("data")
    a.add_argument("sources", nargs="+")
    a.add_argument("--mode", default="free_180", choices=("free_180", "set_one_way", "all_one_way"))
    a.add_argument("--max-sets", type=int)
    a.add_argument("--max-plies", type=int)
    a.add_argument("--max-table-len", type=float, help="mm")
    a.add_argument("--fewer-markers", action="store_true", help="accept 0.05%% more fabric for fewer markers")
    a.add_argument("--out-dir", default="best")
    o = a.parse_args()
    os.makedirs(o.out_dir, exist_ok=True)
    results = []
    for path in sorted(glob.glob(os.path.join(o.data, "*.json"))):
        name = os.path.basename(path)[:-5]
        with open(path, encoding="utf-8") as f:
            inp = json.load(f)
        sizes = [s for s, q in inp["order"].items() if q > 0]
        order, best, n_files = np.array([inp["order"][s] for s in sizes]), {}, 0
        for src in o.sources:
            for g in glob.glob(os.path.join(src, "**", "*.json*"), recursive=True):
                b = os.path.basename(g).split(".json")[0]
                if not (b == name or b.endswith("_" + name) or b.startswith(name + "__")):
                    continue
                n_files += 1
                for count, ps in layouts(g, o.mode, inp):
                    if set(count) - set(sizes):
                        continue
                    mix = tuple(count[s] for s in sizes)
                    length = max(x for p in ps for x, _ in p["vertices"])
                    if max(y for p in ps for _, y in p["vertices"]) > inp["W"] + 0.01:  # made for a wider fabric
                        continue
                    if (any(m > q for m, q in zip(mix, order)) or (o.max_sets and sum(mix) > o.max_sets)
                            or (o.max_table_len and length > o.max_table_len) or (mix in best and best[mix][0] <= length)
                            or not allowed(inp, ps, o.mode)):
                        continue
                    best[mix] = (length, ps)
        try:
            plan = choose_plan(best, order, 2.0, o.fewer_markers, seconds=30) if best else None
        except RuntimeError:
            plan = None
        if plan is None:
            print(f"{name:20} no plan: the pool of {len(best)} mixes cannot make this order exactly")
            continue
        out = {"markers": [], "placements": []}
        for mid, (mix, plies) in enumerate(plan, 1):
            cap = o.max_plies or plies
            out["markers"].append({"marker_id": mid, "spreads": [cap] * (plies // cap) + ([plies % cap] if plies % cap else [])})
            out["placements"] += [{**{k: p[k] for k in KEYS}, "marker_id": mid} for p in best[mix][1]]
        v = validate_cutting_plan(inp, out, mode=o.mode, max_sets=o.max_sets, max_plies=o.max_plies, max_table_len=o.max_table_len)
        results.append(v)
        k = v["kpis"]
        with open(os.path.join(o.out_dir, name + ".json"), "w") as f:
            json.dump(out, f)
        print(f"{name:20} valid={v['valid']} util={k['overall_util_pct']:.2f} fabric={k['total_fabric_m']:.2f}m markers={k['num_markers']} "
              f"spreads={k['independent_spreads']} | {len(best)} mixes from {n_files} files", flush=True)
    print(json.dumps(aggregate_multi_dataset(results)))


if __name__ == "__main__":
    main()
