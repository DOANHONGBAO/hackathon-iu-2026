# The stable version with one module switched off at a time: what every module contributes in five minutes
import glob, json, os, re, shutil, subprocess, sys, time
SHARD, SHARDS, SEEDS = 0, 6, [1]          # replaced by push_ideas.py
SEC = 292
# arm: flags taken away, settings of E taken away; 'full' = the stable version
ARMS = {'full': ((), ()), 'nosym': (('--sym',), ()), 'nocoarse': (('--coarse', '0,90,180,270'), ()), 'nocompact': (('--compact',), ()), 'nofast': (('--fast',), ()), 'norace': (('--race',), ()), 'noends': (('--ends',), ()), 'nolast': ((), ('BIG', 'PAT', 'SZLO', 'SZHI', 'BIGMV', 'EDGE', 'SIMPL', 'VAC', 'VACLP'))}
FULL = ['--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--ends']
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
mine = open(f'{root}/tests.txt').read().split()[SHARD::SHARDS]
out = open(f'{W}/results_{SHARD}.jsonl', 'a')
def run(path, sec, seed, env, extra=(), o='/tmp/o.json'):
    if os.path.exists(o): os.remove(o)
    return subprocess.run([exe, path, '--mode', 'periodic', '--time', str(sec), '--threads', str(TH), '--seed', str(seed), '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', *extra, '--out', o],
                          capture_output=True, text=True, timeout=sec + 90, env=dict(os.environ, **E, **env))
def say(*a): print(*a, f'{(time.time() - T0) / 60:.1f} min', flush=True)
todo = [(f, a, s) for s in SEEDS for f in open(f'{root}/tests.txt').read().split() for a in ARMS]
import random; random.Random(46).shuffle(todo); todo = todo[SHARD::SHARDS]; print(len(todo), 'runs', flush=True)
for f, arm, seed in todo:
    path = f'{root}/tests/{f}'; off, drop = ARMS[arm]; r = dict(file=f, seed=seed, arm=arm)
    try:
        if os.path.exists('/tmp/o.json'): os.remove('/tmp/o.json')
        p = subprocess.run([exe, path, '--mode', 'periodic', '--time', str(SEC), '--threads', str(TH), '--seed', str(seed), *[x for x in FULL if x not in off], '--out', '/tmp/o.json'], capture_output=True, text=True, timeout=SEC + 90, env=dict(os.environ, **{k: v for k, v in E.items() if k not in drop}))
        j = json.loads(p.stdout.strip().splitlines()[-1]); r.update(n=j['n'], util=j['util'], log=j['log'], sec=j['sec'])
        r['valid'] = '"valid": true' in subprocess.run([sys.executable, f'{root}/validate.py', path, '/tmp/o.json'], capture_output=True, text=True).stdout
    except Exception as e: r['error'] = repr(e)[:300]
    out.write(json.dumps(r) + '\n'); out.flush(); say(f, arm, seed, r.get('n'), r.get('valid'), r.get('error', ''))
