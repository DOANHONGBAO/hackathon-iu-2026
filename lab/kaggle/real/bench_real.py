# SPaDe v2 vs v3 on 20 garment-like tests (allowed rotations), 2 min and 5 min budgets, Kaggle CPU.
import glob, json, os, shutil, subprocess, sys, time
SHARD, SHARDS = 0, 2          # replaced by push_real.py
BUDGETS, SEED = [112, 292], 1   # 2 min and 5 min, 8 s safety margin each
T0 = time.time(); W = '/kaggle/working'
def sh(c): print('$', c[:150], flush=True); subprocess.run(c, shell=True, check=True)
find = lambda n: next(p for p in glob.glob('/kaggle/input/**/' + n, recursive=True))
root = os.path.dirname(find('real20.txt')); val = f'{root}/validate.py'
try: import shapely
except ImportError: sh(f'{sys.executable} -m pip install -q shapely')
sh('lscpu | grep -E "Model name|^CPU\\(s\\)|Thread"')
sh('curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal --default-toolchain nightly-2026-12-16')
exe = {}
for v in ('v2', 'v3'):
    B = f'/tmp/{v}'; shutil.copytree(f'{root}/{v}', B)
    sh(f'cd {B} && RUSTFLAGS="-C target-cpu=native" ~/.cargo/bin/cargo build --release --locked --features simd 2>&1 | tail -3')
    exe[v] = f'{B}/target/release/rapxep'
TH = os.cpu_count()
files = open(f'{root}/real20.txt').read().split()[SHARD::SHARDS]
from shapely.geometry import Polygon
out = open(f'{W}/results_{SHARD}.jsonl', 'a')
for k, name in enumerate(files):
    f = f'{root}/tests/{name}'; inst = json.load(open(f))
    for sec in BUDGETS:
        for v in ('v2', 'v3'):
            o = f'/tmp/{v}_{sec}.json'; t = time.time()
            cmd = [exe[v], f, '--mode', 'periodic', '--time', str(sec), '--threads', str(TH), '--seed', str(SEED), '--out', o] + (['--v3'] if v == 'v3' else [])
            try:
                if os.path.exists(o): os.remove(o)
                p = subprocess.run(cmd, capture_output=True, text=True, timeout=sec + 60)
                wall = time.time() - t; r = json.loads(p.stdout.strip().splitlines()[-1])
                r['check'] = json.loads(subprocess.run([sys.executable, val, f, o], capture_output=True, text=True).stdout)
                pl = json.load(open(o))['placements']
                mx = max((x for q in pl for x, _ in q['vertices']), default=1)
                r['util_used'] = sum(Polygon(q['vertices']).area for q in pl) / (inst['W'] * mx)
            except Exception as e: wall = time.time() - t; r = {'file': name, 'error': repr(e)[:300]}
            r.update(version=v, budget=sec, wall=round(wall, 2), threads=TH, style=inst.get('style', 'mix'), rotations=inst['rotations'])
            out.write(json.dumps(r) + '\n'); out.flush()
            print(k + 1, '/', len(files), name, v, sec, r.get('n'), r.get('check', {}).get('valid'), f'{(time.time() - T0) / 60:.1f} min', flush=True)
