"""Pick training files whose best periodic block is almost dense enough for one more set, for tuning experiments.
usage: pick.py results.jsonl [more.jsonl ...] --out ids.txt
Files of files20.txt and dev8.txt are left out. Compare variants on new seeds: the seeds of these logs decided the choice."""
import argparse
import glob
import json
from pathlib import Path
import random
import re

HERE = Path(__file__).resolve().parent


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('logs', nargs='+')
    p.add_argument('--out', type=Path, required=True)
    p.add_argument('--variant', default='spade')
    p.add_argument('--count', type=int, default=40)
    p.add_argument('--range', type=float, nargs=2, default=[-1.0, 0.5], help='Block density minus the density that one more set needs, in points')
    a = p.parse_args()
    skip = {int(i) for f in ('files20.txt', 'dev8.txt') for i in (HERE / f).read_text().split()}
    seen, near = set(), set()
    for path in [f for pattern in a.logs for f in glob.glob(pattern)]:
        for line in open(path, encoding='utf-8'):
            r = json.loads(line)
            i, c = int(re.search(r'\d+', r['file'])[0]), r.get('check', {})
            dens = [float(x) for x in re.findall(r'k\d+ ([\d.]+)%', r.get('log', ''))]
            if r.get('variant') != a.variant or i in skip or not c.get('valid') or not c['n'] or not dens:
                continue
            seen.add(i)
            if a.range[0] <= max(dens) - 100 * c['util'] * (c['n'] + 1) / c['n'] <= a.range[1]:
                near.add(i)
    if len(near) < a.count:
        p.error(f'Only {len(near)} of {len(seen)} files are in the range; widen --range or lower --count.')
    ids = sorted(random.Random(11).sample(sorted(near), a.count))
    with a.out.open('x', encoding='utf-8', newline='\n') as f:  # never replaces an earlier choice
        f.write(' '.join(f'{i:06d}' for i in ids) + '\n')
    print(f'{len(near)} of {len(seen)} files are near one more set; {a.count} written to {a.out}')


if __name__ == '__main__':
    main()
