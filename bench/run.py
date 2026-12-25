"""Run a fresh, validated benchmark. Existing runs are never overwritten."""
import argparse
import json
import os
from pathlib import Path
import subprocess
import time

from validate import check

ROOT = Path(__file__).resolve().parents[1]
TRAIN = ROOT / 'data/extracted/ITHackathon-main/train'
EXE = ROOT / 'solver/target/release' / ('rapxep.exe' if os.name == 'nt' else 'rapxep')
MODES = ('cold', 'warm', 'multi', 'lns', 'rko', 'rkosep', 'periodic', 'spade')
# SPaDe v4 is the periodic mode with all later stages switched on
SPADE = ['--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--ends']
SPADE_ROT45 = ['--sym', '--compact', '--fast', '--race', '--ends']


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('outdir', type=Path)
    inputs = p.add_mutually_exclusive_group()
    inputs.add_argument('--ids', type=Path, help='File containing whitespace-separated train IDs')
    inputs.add_argument('--input', type=Path, help='Single instance, defaults to data/stress/concave.json')
    p.add_argument('--modes', nargs='+', choices=MODES, default=['warm', 'spade'])
    p.add_argument('--seconds', type=float, default=112)
    p.add_argument('--threads', type=int, default=8)
    p.add_argument('--seed', type=int, default=1)
    p.add_argument('--rot45', action='store_true', help='Restrict rotations to multiples of 45 degrees')
    p.add_argument('--quick', action='store_true', help='Use fast translation LP, dual-guided relocation and restart search (for --rot45)')
    p.add_argument('--opt', action='store_true', help='Enable fast zero-alloc compaction (2-DOF/3-DOF), DOP-8 + register-unrolled SIMD eval, active-axis CD, and improved end stage (works for both free rotation and --rot45)')
    p.add_argument('--exe', type=Path, default=EXE)
    a = p.parse_args()
    if not a.exe.is_file():
        p.error(f'Build solver first. Missing {a.exe}')
    if not (a.seconds > 0 and a.threads > 0 and a.seed >= 0):
        p.error('Use positive seconds and threads, and a nonnegative seed.')
    files = ([TRAIN / f'set_{int(i):06d}.json' for i in a.ids.read_text().split()]
             if a.ids else [a.input or ROOT / 'data/stress/concave.json'])
    if not files or len(files) != len(set(files)) or len(a.modes) != len(set(a.modes)):
        p.error('Need unique inputs and modes.')
    for f in files:
        if not f.is_file():
            p.error(f'Missing {f}. See README for the training dataset.')
    a.outdir.mkdir(parents=True, exist_ok=False)
    with (a.outdir / 'results.jsonl').open('x', encoding='utf-8') as log:
        for f in files:
            inp = json.loads(f.read_text(encoding='utf-8'))
            for mode in a.modes:
                dest = a.outdir / f'{mode}_{f.name}'
                spade_flags = SPADE_ROT45 if a.rot45 else SPADE
                cmd = [str(a.exe.resolve()), str(f), '--mode', 'periodic' if mode == 'spade' else mode, '--time', str(a.seconds),
                       '--threads', str(a.threads), '--seed', str(a.seed), '--out', str(dest)] + (spade_flags if mode == 'spade' else [])
                if a.rot45:
                    cmd.append('--rot45')
                if a.quick:
                    cmd.append('--quick')
                if a.opt:
                    cmd.append('--opt')
                start = time.perf_counter()
                result = subprocess.run(cmd, capture_output=True, text=True, timeout=a.seconds + 60)
                wall = time.perf_counter() - start
                if result.returncode:
                    raise SystemExit(f'{f.name} {mode}: {result.stderr}')
                row = json.loads(result.stdout) | {'mode': mode}
                score = check(inp, json.loads(dest.read_text(encoding='utf-8')), rot45=a.rot45)
                row.update(rot45=a.rot45, quick=a.quick, opt=a.opt, wall=round(wall, 3), threads=a.threads, seed=a.seed, check=score)
                if score['mingap'] == float('inf'):
                    score['mingap'] = None
                print(json.dumps(row, allow_nan=False), file=log, flush=True)
                print(f"{f.name} {mode}: n={score['n']} util={score['util']:.2%} wall={wall:.2f}s", flush=True)
                if not score['valid'] or row['n'] != score['n']:
                    raise SystemExit(f"Check failed: {score}")


if __name__ == '__main__':
    main()
