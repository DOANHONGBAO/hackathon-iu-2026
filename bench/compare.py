"""Paired comparison of variants. usage: compare.py results.jsonl [more.jsonl ...] [--base periodic]
Only (file, seed) pairs that every variant has are compared. Invalid, failed or >120 s runs score 0 sets, as in the contest.
'block' is the density of the best periodic block in the log: it moves before the number of sets does, so use it to spot small gains."""
import argparse
import collections
import glob
import json
import random
import re

AREA = 6000 * 1500


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('logs', nargs='+')
    p.add_argument('--base', default='periodic')
    p.add_argument('--variants', nargs='+', help='Only these and the base; default all in the logs')
    a = p.parse_args()
    runs = collections.defaultdict(dict)
    for pattern in a.logs:
        paths = glob.glob(pattern)  # Windows shells do not expand wildcards
        if not paths:
            p.error(f'No file matches {pattern}')
        for path in paths:
            with open(path, encoding='utf-8') as f:
                for line in f:
                    r = json.loads(line)
                    name, key = r.get('variant', r['mode']), (r['file'], r.get('seed'))
                    if a.variants and name not in (a.base, *a.variants):
                        continue
                    if key in runs[name]:
                        p.error(f'{name} {key} appears twice; compare one run of it at a time.')
                    runs[name][key] = r
    if a.base not in runs:
        p.error(f'No runs of base {a.base}; found {sorted(runs)}')
    keys = sorted(set.intersection(*(set(v) for v in runs.values())), key=str)
    if not keys:
        p.error('The variants share no (file, seed) pair; choose some with --variants.')
    ok = lambda r: r.get('check', {}).get('valid') is True and r['wall'] <= 120
    n = lambda r: r['check']['n'] if ok(r) else 0
    wa = lambda r: r['check']['WA'] if ok(r) else AREA

    def se(x):
        m = sum(x) / len(x)
        return (sum((y - m) ** 2 for y in x) / max(1, len(x) - 1) / len(x)) ** 0.5

    def block(r):
        d = re.findall(r'k\d+ ([\d.]+)%', r.get('log', ''))
        return max(map(float, d)) if d else None

    base = runs[a.base]
    print(f'{len(keys)} paired runs, base {a.base}')
    print(f"{'variant':16s} {'sets':>6s} {'util%':>6s} {'W/T/L':>10s} {'waste vs base [95% CI]':>28s} {'block pp+-se':>12s} {'bad':>4s} {'wall max':>8s}")
    for name in sorted(runs, key=lambda v: v != a.base):
        v = runs[name]
        diff = [n(v[k]) - n(base[k]) for k in keys]
        pairs = [(wa(v[k]), wa(base[k])) for k in keys]
        change = lambda q: 100 * (sum(x for x, _ in q) / sum(y for _, y in q) - 1)
        rng = random.Random(0)
        boot = sorted(change(rng.choices(pairs, k=len(pairs))) for _ in range(2000))
        blocks = [(block(v[k]), block(base[k])) for k in keys]
        blocks = [x - y for x, y in blocks if x is not None and y is not None]
        waste = '-' if name == a.base else f'{change(pairs):+.2f}% [{boot[50]:+.2f}, {boot[1949]:+.2f}]'
        print(f"{name:16s} {sum(n(v[k]) for k in keys):6d} {100 * (1 - sum(x for x, _ in pairs) / AREA / len(keys)):6.2f} "
              f"{sum(d > 0 for d in diff)}/{sum(d == 0 for d in diff)}/{sum(d < 0 for d in diff):<3d}".ljust(41)
              + f"{waste:>28s} {f'{sum(blocks) / len(blocks):+.2f}+-{se(blocks):.2f}' if blocks else '-':>12s} {sum(not ok(v[k]) for k in keys):4d} {max(v[k]['wall'] for k in keys):8.1f}")


if __name__ == '__main__':
    main()
