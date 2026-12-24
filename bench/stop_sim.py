"""Replay the --stop rule of the periodic mode on logs of runs without it: sets lost and time saved.
usage: stop_sim.py results.jsonl [more.jsonl ...] [--variant spade]
The rule is evaluated after stage 1 and after every round, like in the solver (give_up in main.rs)."""
import argparse
import glob
import json
import re


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('logs', nargs='+')
    p.add_argument('--variant')
    p.add_argument('--start', type=float, default=3.0, help='largest gap (points of density) worth pursuing after stage 1')
    p.add_argument('--end', type=float, default=0.5, help='the same at the end of the run')
    p.add_argument('--time', type=float, default=112.0, help='--time of the runs')
    a = p.parse_args()
    runs = lost = files = early = 0
    before = after = 0.0
    for line in (x for g in a.logs for f in glob.glob(g) for x in open(f, encoding='utf-8')):
        r = json.loads(line)
        c = r.get('check', {})
        if a.variant and r.get('variant') != a.variant or not c.get('valid') or not c['n']:
            continue
        one = 100 * c['util'] / c['n']
        blocks = [(float(t), float(d)) for t, d in re.findall(r'([\d.]+)s (?:stage1|round\d+) k\d+ ([\d.]+)%', r['log'])]
        sets = [(float(t), int(n)) for t, n in re.findall(r'([\d.]+)s (?:shelves )?n=(\d+)', r['log'])]
        stop = None
        for t, dens in blocks:
            have = max((n for q, n in sets if q <= t + 0.3), default=0)
            share = min(max((t / a.time - 0.3) / 0.7, 0), 1)
            if have and one * (have + 1) - dens > a.start + (a.end - a.start) * share:
                stop = t
                break
        runs += 1
        before += r['wall']
        after += r['wall'] if stop is None else stop + 1
        if stop is not None:
            early += 1
            d = c['n'] - max(n for q, n in sets if q <= stop + 0.3)
            lost += d
            files += d > 0
    print(f'{runs} runs, {early} stopped early; {lost} sets lost in {files} runs; mean time {before / runs:.1f} -> {after / runs:.1f} s')


if __name__ == '__main__':
    main()
