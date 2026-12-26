# Starts from fast skeletons: the larger pieces of one set pushed against each other in tens of thousands of orders (lanes.py), the best eight are the first starts of SPaDe. 20 random files not used for tuning. Kaggle CPU.
import glob, json, os, re, shutil, subprocess, sys, time
SHARD, SHARDS, SEEDS = 0, 6, [1]          # replaced by push_ideas.py
SEC, LSEC = 292, 5
E = {'BIG': '0.12,0.78,1', 'PAT': '10', 'SZLO': '0.02', 'SZHI': '0.1', 'BIGMV': '0.7', 'EDGE': '1', 'SIMPL': '0.0002', 'VAC': '0.3', 'VACLP': '1'}
T0 = time.time(); W = '/kaggle/working'
def sh(c): print('$', c[:150], flush=True); subprocess.run(c, shell=True, check=True)
root = os.path.dirname(next(p for p in glob.glob('/kaggle/input/**/tests.txt', recursive=True)))
sh('lscpu | grep -E "Model name|^CPU\\(s\\)|Thread"')
sh('curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal --default-toolchain nightly-2026-12-16')
B = '/tmp/v4'; shutil.copytree(f'{root}/v4', B); sys.path[:0] = [f'{B}/lib', root]
sh(f'cd {B} && RUSTFLAGS="-C target-cpu=native" ~/.cargo/bin/cargo build --release --locked --features simd 2>&1 | tail -3')
import numpy as np, tmpl, lanes
exe = f'{B}/target/release/rapxep'; TH = os.cpu_count(); H = 1501.98
mine = open(f'{root}/tests.txt').read().split()[SHARD::SHARDS]
out = open(f'{W}/results_{SHARD}.jsonl', 'a')
def run(path, sec, seed, env, extra=(), o='/tmp/o.json'):
    if os.path.exists(o): os.remove(o)
    return subprocess.run([exe, path, '--mode', 'periodic', '--time', str(sec), '--threads', str(TH), '--seed', str(seed), '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', *extra, '--out', o],
                          capture_output=True, text=True, timeout=sec + 90, env=dict(os.environ, **E, **env))
def say(*a): print(*a, f'{(time.time() - T0) / 60:.1f} min', flush=True)
for f in mine:
    path = f'{root}/tests/{f}'; F = tmpl.load(path)
    for i, seed in enumerate(SEEDS):
        for arm in (('no', 'lane') if i % 2 == 0 else ('lane', 'no')):
            r = dict(file=f, seed=seed, arm=arm); t = time.time()
            try:
                if arm == 'lane': # the search is part of the five minutes
                    (a, x), (b, y) = [lanes.search(path, LSEC, seed, 4, thr=q) for q in (.12, .35)]; L = [z for p in zip(a, b) for z in p] + a[len(b):] + b[len(a):]
                    json.dump([dict(k=z['k'], w=z['w'], pls=z['pls']) for z in L], open('/tmp/lib.json', 'w')); r.update(starts=[(z['big'], round(z['own'], 1)) for z in L], lanes=[x, y])
                    if i == 0: say('  skeletons', f, x, y)
                p = run(path, int(SEC - (time.time() - t)), seed, dict(SAVEBLK='/tmp/s.json', **({} if arm == 'no' else dict(LIB='/tmp/lib.json'))), ['--ends'])
                j = json.loads(p.stdout.strip().splitlines()[-1]); r.update(n=j['n'], util=j['util'], log=j['log'])
                b = json.load(open('/tmp/s.json')); r['dens'] = [(x['k'], round(x['k'] * F['area'] / x['w'] / 1500, 5)) for x in b][:6]
                r['valid'] = subprocess.run([sys.executable, f'{root}/validate.py', path, '/tmp/o.json'], capture_output=True, text=True).stdout.strip()[-300:]
            except Exception as e: r['error'] = repr(e)[:300]
            out.write(json.dumps(r) + '\n'); out.flush()
            say(f, seed, arm, 'n', r.get('n'), f"{100 * r.get('util', 0):.2f}", 'block', r.get('dens', [None])[0], (re.findall(r'best starts \[[^\]]*\]', r.get('log', '')) or [''])[-1], '"valid": true' in r.get('valid', ''), r.get('error', ''))
