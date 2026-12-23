"""Run a fresh, validated benchmark. Existing runs are never overwritten.
Variants are named solver settings from variants.json; compare them with compare.py."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time

from validate import angles, check

ROOT = Path(__file__).resolve().parents[1]
TRAIN = ROOT / 'data/extracted/ITHackathon-main/train'
EXE = ROOT / 'solver/target/release' / ('rapxep.exe' if os.name == 'nt' else 'rapxep')
VARIANTS = json.loads((ROOT / 'bench/variants.json').read_text(encoding='utf-8'))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('outdir', type=Path)
    inputs = p.add_mutually_exclusive_group()
    inputs.add_argument('--ids', type=Path, help='File containing whitespace-separated train IDs')
    inputs.add_argument('--input', type=Path, help='Single instance, defaults to data/stress/concave.json')
    p.add_argument('--variants', '--modes', nargs='+', choices=VARIANTS, default=['warm', 'spade'])
    p.add_argument('--rot', default='file', help="Allowed rotation step in degrees, 'free', or 'file' for the input's own `rotations`. A variant's own rot wins.")
    p.add_argument('--seconds', type=float, default=112)
    p.add_argument('--threads', type=int, default=8)
    p.add_argument('--seed', type=int, nargs='+', default=[1])
    p.add_argument('--exe', type=Path, default=EXE)
    a = p.parse_args()
    if not a.exe.is_file():
        p.error(f'Build solver first. Missing {a.exe}')
    if not (a.seconds > 0 and a.threads > 0 and min(a.seed) >= 0):
        p.error('Use positive seconds and threads, and nonnegative seeds.')
    try:
        angles(a.rot, {})
    except ValueError as e:
        p.error(str(e))
    files = ([TRAIN / f'set_{int(i):06d}.json' for i in a.ids.read_text().split()]
             if a.ids else [a.input or ROOT / 'data/stress/concave.json'])
    if not files or len(files) != len(set(files)) or len(a.variants) != len(set(a.variants)) or len(a.seed) != len(set(a.seed)):
        p.error('Need unique inputs, variants and seeds.')
    for f in files:
        if not f.is_file():
            p.error(f'Missing {f}. See README for the training dataset.')
    a.outdir.mkdir(parents=True, exist_ok=False)
    with (a.outdir / 'results.jsonl').open('x', encoding='utf-8') as log:
        for f in files:
            inp = json.loads(f.read_text(encoding='utf-8'))
            for seed in a.seed:
                for name in a.variants:
                    v = VARIANTS[name]
                    rot = v.get('rot', a.rot)
                    dest = a.outdir / f"{name}{f'_s{seed}' if len(a.seed) > 1 else ''}_{f.name}"
                    cmd = [str(a.exe.resolve()), str(f), '--mode', v['mode'], '--rot', rot, '--time', str(a.seconds),
                           '--threads', str(a.threads), '--seed', str(seed), '--out', str(dest), *v.get('args', [])]
                    start = time.perf_counter()
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=a.seconds + 60,
                                            env={**os.environ, **v.get('env', {})})
                    wall = time.perf_counter() - start
                    if result.returncode:
                        raise SystemExit(f'{f.name} {name}: {result.stderr}')
                    row = json.loads(result.stdout)
                    score = check(inp, json.loads(dest.read_text(encoding='utf-8')), rot)
                    row.update(variant=name, rot=rot, wall=round(wall, 3), threads=a.threads, seed=seed, check=score)
                    if score['mingap'] == float('inf'):
                        score['mingap'] = None
                    print(json.dumps(row, allow_nan=False), file=log, flush=True)
                    print(f"{f.name} {name} rot={rot} seed={seed}: n={score['n']} util={score['util']:.2%} wall={wall:.2f}s", flush=True)
                    if not score['valid'] or row['n'] != score['n']:
                        raise SystemExit(f"Check failed: {score}")


if __name__ == '__main__':
    main()
