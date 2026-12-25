"""Compare end-stage variants on the same blocks: python bench/lab.py "kaggle/out/downloads/perinest-NAME-*/results_*.jsonl" [--base spade-180]
Needs logs of `push.py run --lab`. Cost: mm of fabric the best ends need on top of an endless pattern of the densest block. All variants of a file and
seed search the ends of the same blocks, so the differences are paired."""
import argparse, glob, json, statistics as S


def cost(r, t):
    """Best cost after t seconds; before the first gain the first known value"""
    v = [c for s, c in r['trace'] if s <= t]
    return min(v) if v else r['trace'][0][1]


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('logs', nargs='+'); p.add_argument('--base', default='spade-180'); p.add_argument('--files', action='store_true', help='One line per file and seed')
    a = p.parse_args()
    R = [json.loads(l) for g in a.logs for f in glob.glob(g) for l in open(f, encoding='utf-8')]
    bad = [r for r in R if 'error' in r or not r['trace']]
    for r in bad: print('NO RESULT', r['file'], r['seed'], r['variant'], r.get('error', 'no ends')[-200:])
    R = [r for r in R if r not in bad]
    by = {}
    for r in R: by.setdefault(r['variant'], {})[r['file'], r['seed']] = r
    names = [a.base] + [v for v in by if v != a.base]
    keys = sorted(set.intersection(*(set(by[v]) for v in names)))
    end = max(r['sec'] for r in R)
    ts = [t for t in (5, 10, 15, 22, 30, 45, 60, 90, 120) if t < end + 2]
    print(f'{len(keys)} blocks x seeds in all variants; mean cost in mm after ... seconds; difference to {a.base} at the end +- standard error; layouts that hold all sets')
    print(f"{'':12}" + ''.join(f'{t:>7}' for t in ts) + '   difference     better/worse   valid   hops  setup separate repair compact (ms per hop)')
    for v in names:
        X = [by[v][k] for k in keys]
        d = [cost(x, 1e9) - cost(by[a.base][k], 1e9) for x, k in zip(X, keys)]
        se = S.stdev(d) / len(d) ** .5 if len(d) > 1 else 0
        h = max(1, sum(x['hops'] for x in X))
        print(f'{v:12}' + ''.join(f'{S.mean(cost(x, t) for x in X):7.0f}' for t in ts) + f'  {S.mean(d):+6.1f} +- {se:4.1f}   {sum(x < -1 for x in d):3}/{sum(x > 1 for x in d):<3}      {sum(x["ok"] for x in X)}/{len(X)} {h / len(X):7.0f}'
              + ''.join(f'{1000 * sum(x[c] for x in X) / h:8.1f}' for c in ('setup', 'separate', 'repair', 'compact')))
    if a.files:
        for k in keys:
            r = by[a.base][k]; print(k[0][4:10], k[1], f"k{r['k']} n{r['n']} {r['dens']:.2f}%", ' '.join(f"{v} {cost(by[v][k], 1e9):.0f}" for v in names))
