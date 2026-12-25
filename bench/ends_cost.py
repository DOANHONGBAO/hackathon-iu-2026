"""Fabric lost at the two ends: python bench/ends_cost.py LOG.jsonl [--variant NAME]
Every end attempt in a log gives the target n, the length the pattern leaves free for n sets and how much too long the best ends were; their sum is
what the ends cost compared with an endless pattern. Only sums up the last attempt of each run."""
import argparse, json, re, statistics as S

L = 6000


def ends(r):
    out = []
    for m in re.finditer(r'ends n=(\d+) spare (-?[\d.]+)%(.*?)(?=ends n=|$)', r['log']):
        t, sp = re.findall(r'(-?\d+) mm too long', m[3]), float(m[2])
        if t: out.append((int(m[1]), L * sp / (100 + sp) + int(t[-1]), L * sp / (100 + sp)))
    return out


def reach(r):
    """Sets plus the share of the next one that was reached: less noisy than whole sets. A run that never tried the next set is taken to need 100 mm
    for the ends on top of what its pattern lacks."""
    if r['log'] in ('panic', 'watchdog'): return r['check']['n']  # no log of the search
    n, d = r['check']['n'], float(re.findall(r'(?:stage1|round\d+) k\d+ ([\d.]+)%', r['log'])[-1]) / 100
    e = [x for x in ends(r) if x[0] == n + 1]
    free = L * (1 - (n + 1) / r['check']['ub'] / d)
    miss = min([100 - free] + [c - s for _, c, s in e]) if e else 100 - free
    return n + 1 - min(max(miss / (L / (n + 1)), 0), 1)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('logs', nargs='+'); p.add_argument('--variant', default='spade-180')
    a = p.parse_args()
    for f in a.logs:
        R = [r for r in map(json.loads, open(f, encoding='utf-8')) if r['variant'] == a.variant and 'error' not in r]
        last = [e[-1][1] for e in map(ends, R) if e]
        room = []  # length left for n + 1 sets if the ends cost nothing
        for r in R:
            d = float(re.findall(r'(?:stage1|round\d+) k\d+ ([\d.]+)%', r['log'])[-1]) / 100
            room.append(L - (r['check']['n'] + 1) / r['check']['ub'] * L / d)
        print(f"{f}: {len(R)} runs, {len(last)} with an end attempt, ends cost {S.median(last):.0f} mm (median) {S.mean(last):.0f} mm (mean); "
              f"one more set would fit with free ends in {sum(x > 0 for x in room)}, by more than 60 mm in {sum(x > 60 for x in room)}")
        print(f"    sets {sum(r['check']['n'] for r in R)}, with the part of the next set that was reached {sum(map(reach, R)):.1f}")
