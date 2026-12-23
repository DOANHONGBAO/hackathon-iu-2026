"""Mean score of SPaDe v4 logs. Usage: python bench/summ_v4.py [LOG...] [--ids bench/files20.txt]"""
import argparse
import collections
import json
from pathlib import Path
import statistics as st

ROOT = Path(__file__).resolve().parent
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('logs', nargs='*', type=Path, default=sorted((ROOT / 'v4').glob('*.jsonl')))
p.add_argument('--ids', type=Path, help='Only these files, for example bench/files20.txt')
a = p.parse_args()
ids = {int(i) for i in a.ids.read_text().split()} if a.ids else None
print(f"{'log':24s} files runs  sets/seed  score %  valid  max wall s")
for log in a.logs:
    runs = collections.defaultdict(list)
    for line in log.read_text(encoding='utf-8').splitlines():
        r = json.loads(line)
        if ids is None or int(r['file'][4:10]) in ids:
            runs[r['file']].append(r)
    rows = [r for v in runs.values() for r in v]
    if not rows:
        continue
    # an invalid layout counts as an empty sheet
    util = [st.mean(r['check']['util'] if r['check']['valid'] else 0 for r in v) for v in runs.values()]
    sets = sum(st.mean(r['check']['n'] if r['check']['valid'] else 0 for r in v) for v in runs.values())
    print(f"{log.name:24s} {len(runs):5d} {len(rows):4d} {sets:10.1f} {100 * st.mean(util):8.2f}  {sum(r['check']['valid'] for r in rows)}/{len(rows)}  {max(r['wall'] for r in rows):8.1f}")
