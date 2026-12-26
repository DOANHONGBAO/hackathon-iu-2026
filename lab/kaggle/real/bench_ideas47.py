# Time rule: stop at 3 minutes when the best block misses more than 1 % for one more set, run again up to 10 minutes per file while it misses less
import glob, json, os, re, shutil, subprocess, sys, time
SHARD, SHARDS, SEEDS = 0, 6, [1]          # replaced by push_ideas.py
SEC = 292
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
CAP, X = 10, 1.0
todo = [(f, s) for s in SEEDS for f in open(f'{root}/tests.txt').read().split()][SHARD::SHARDS]; print(len(todo), 'files', flush=True)
for f, seed in todo:
    path = f'{root}/tests/{f}'; F = tmpl.load(path); V = []
    room = lambda: 100 * (9e4 * max(r['block'] for r in V) / F['area'] / (max(r['n'] for r in V) + 1) - 1)
    while not V or (room() > -X and sum(r['sec'] for r in V) + SEC <= 60 * CAP + 20 and len(V) < 4):
        r = dict(file=f, seed=seed, run=len(V) + 1, n=0, util=0, block=0, sec=SEC); t = time.time()
        try:
            if os.path.exists('/tmp/o.json'): os.remove('/tmp/o.json')
            p = subprocess.run([exe, path, '--mode', 'periodic', '--time', str(SEC), '--threads', str(TH), '--seed', str(1000 * seed + len(V)), '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--ends', '--out', '/tmp/o.json'], capture_output=True, text=True, timeout=SEC + 90, env=dict(os.environ, **E, STOPAT='0.6', STOPGAP=str(X)))
            r['sec'] = round(time.time() - t, 1); j = json.loads(p.stdout.strip().splitlines()[-1]); r['log'] = j['log']; r['block'] = max(float(x) for x in re.findall(r'k\d+ ([\d.]+)%', j['log']))
            r['valid'] = '"valid": true' in subprocess.run([sys.executable, f'{root}/validate.py', path, '/tmp/o.json'], capture_output=True, text=True).stdout
            if r['valid']: r.update(n=j['n'], util=j['util'])
        except Exception as e: r['error'] = repr(e)[:300]
        V.append(r); out.write(json.dumps(r) + '\n'); out.flush(); say(f, seed, r['run'], r['n'], r['sec'], r.get('valid'), r.get('error', ''))
        if 'error' in r: break
