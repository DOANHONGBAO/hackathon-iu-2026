# SPaDe on 20 complete shirts and jackets made with FreeSewing (4 designs x 5 sizes): how well do blocks cope with garments unlike the training files? Kaggle CPU.
import glob, json, os, re, shutil, subprocess, sys, time
SHARD, SHARDS, SEEDS = 0, 6, [1]          # replaced by push_ideas.py
SEC, LSEC, NEAR, TOP = 292, 75, 8, 2
E = {'BIG': '0.12,0.78,1', 'PAT': '10', 'SZLO': '0.02', 'SZHI': '0.1', 'BIGMV': '0.7', 'EDGE': '1', 'SIMPL': '0.0002', 'VAC': '0.3', 'VACLP': '1'}
T0 = time.time(); W = '/kaggle/working'
def sh(c): print('$', c[:150], flush=True); subprocess.run(c, shell=True, check=True)
root = os.path.dirname(next(p for p in glob.glob('/kaggle/input/**/tests.txt', recursive=True)))
sh('lscpu | grep -E "Model name|^CPU\\(s\\)|Thread"')
sh('curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal --default-toolchain nightly-2026-12-16')
B = '/tmp/v4'; shutil.copytree(f'{root}/v4', B); sys.path[:0] = [f'{B}/lib', root]
sh(f'cd {B} && RUSTFLAGS="-C target-cpu=native" ~/.cargo/bin/cargo build --release --locked --features simd 2>&1 | tail -3')
import numpy as np, tmpl
exe = f'{B}/target/release/rapxep'; TH = os.cpu_count(); H = 1501.98
jobs = [(f, sd) for sd in SEEDS for f in open(f'{root}/tests.txt').read().split()][SHARD::SHARDS]
out = open(f'{W}/results_{SHARD}.jsonl', 'a')
def run(path, sec, seed, env, extra=(), o='/tmp/o.json'):
    if os.path.exists(o): os.remove(o)
    return subprocess.run([exe, path, '--mode', 'periodic', '--time', str(sec), '--threads', str(TH), '--seed', str(seed), '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', *extra, '--out', o],
                          capture_output=True, text=True, timeout=sec + 90, env=dict(os.environ, **E, **env))
def say(*a): print(*a, f'{(time.time() - T0) / 60:.1f} min', flush=True)
for f, seed in jobs:
    path = f'{root}/tests/{f}'; F = tmpl.load(path); r = dict(file=f, seed=seed, need=[round(n * F['area'] / 9e6, 4) for n in range(1, int(9e6 / F['area']) + 2)])
    try:
        p = run(path, SEC, seed, dict(SAVEBLK='/tmp/s.json'), ['--ends']); j = json.loads(p.stdout.strip().splitlines()[-1]); r.update(n=j['n'], util=j['util'], log=j['log'], sec=j['sec'])
        r['out'] = json.load(open('/tmp/o.json'))
        if os.path.exists('/tmp/s.json'): r['dens'] = [(x['k'], round(x['k'] * F['area'] / x['w'] / 1500, 5)) for x in json.load(open('/tmp/s.json'))][:6]; os.remove('/tmp/s.json')
        r['valid'] = subprocess.run([sys.executable, f'{root}/validate.py', path, '/tmp/o.json'], capture_output=True, text=True).stdout.strip()[-300:]
    except Exception as e: r['error'] = repr(e)[:300]
    out.write(json.dumps(r) + '\n'); out.flush()
    say(f, seed, 'n', r.get('n'), f"{100 * r.get('util', 0):.2f}", 'block', r.get('dens', [None])[0], 'next set needs', r['need'][r.get('n', 0)] if r.get('n', 0) < len(r['need']) else None, '"valid": true' in r.get('valid', ''), r.get('error', ''))
