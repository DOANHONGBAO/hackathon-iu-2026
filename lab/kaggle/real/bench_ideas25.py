# SPaDe idea screening: base vs four switches of v4, same machine and seed for every test, 2 min each. Kaggle CPU.
import glob, json, os, re, shutil, subprocess, sys, time
SHARD, SHARDS, SEEDS = 0, 6, [1]          # replaced by push_ideas.py
SEC = 112
CO = ['--coarse', '0,90,180,270']   # the solver ignores it when the test fixes the rotations
VARS = {v: ['--sym', '--compact', '--fast', '--race', '--ends'] + CO for v in ('quick25',)}
ENV = {'quick25': {'BIG': '0.12,0.78,1', 'PAT': '10', 'SZLO': '0.02', 'SZHI': '0.1', 'BIGMV': '0.7', 'EDGE': '1', 'SIMPL': '0.0002', 'VAC': '0.3', 'VACLP': '1', 'QUICK': '1'}}
TIME = {'quick25': 292}
T0 = time.time(); W = '/kaggle/working'
def sh(c): print('$', c[:150], flush=True); subprocess.run(c, shell=True, check=True)
root = os.path.dirname(next(p for p in glob.glob('/kaggle/input/**/tests.txt', recursive=True)))
try: import shapely
except ImportError: sh(f'{sys.executable} -m pip install -q shapely')
from shapely.geometry import Polygon
sh('lscpu | grep -E "Model name|^CPU\\(s\\)|Thread"')
sh('curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal --default-toolchain nightly-2026-12-16')
B = '/tmp/v4'; shutil.copytree(f'{root}/v4', B)
sh(f'cd {B} && RUSTFLAGS="-C target-cpu=native" ~/.cargo/bin/cargo build --release --locked --features simd 2>&1 | tail -3')
exe = f'{B}/target/release/rapxep'; TH = os.cpu_count()
files = open(f'{root}/tests.txt').read().split()[SHARD::SHARDS]
out = open(f'{W}/results_{SHARD}.jsonl', 'a')
for seed in SEEDS:
    for k, name in enumerate(files):
        f = f'{root}/tests/{name}'; inst = json.load(open(f)); vs = list(VARS)
        vs = vs[k % len(vs):] + vs[:k % len(vs)]
        for v in vs:
            o = f'/tmp/{v}.json'; t = time.time()
            try:
                if os.path.exists(o): os.remove(o)
                p = subprocess.run([exe, f, '--mode', 'periodic', '--time', str(TIME.get(v, SEC)), '--threads', str(TH), '--seed', str(seed), '--out', o] + VARS[v], capture_output=True, text=True, timeout=TIME.get(v, SEC) + 60, env=dict(os.environ, **ENV.get(v, {})))
                wall = time.time() - t; r = json.loads(p.stdout.strip().splitlines()[-1])
                r['check'] = json.loads(subprocess.run([sys.executable, f'{root}/validate.py', f, o], capture_output=True, text=True).stdout)
                r['stderr'] = p.stderr[-300:]
                pl = json.load(open(o))['placements']; mx = max(x for q in pl for x, _ in q['vertices'])
                r['util_used'] = sum(Polygon(q['vertices']).area for q in pl) / (inst['W'] * mx)
            except Exception as e: wall = time.time() - t; r = {'error': repr(e)[:300]}
            r.update(file=name, version=v, seed=seed, wall=round(wall, 2), threads=TH, rotations=inst.get('rotations') or [])
            out.write(json.dumps(r) + '\n'); out.flush()
            print(seed, k + 1, '/', len(files), name, v, r.get('n'), r.get('check', {}).get('valid'), 'dens', max([float(x) for x in re.findall(r'k\d+ ([\d.]+)%', r.get('log', ''))] or [0]), f'{(time.time() - T0) / 60:.1f} min', flush=True)
