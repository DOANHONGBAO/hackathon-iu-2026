# SPaDe idea screening: base vs four switches of v4, same machine and seed for every test, 2 min each. Kaggle CPU.
import glob, json, os, re, shutil, subprocess, sys, time
SHARD, SHARDS, SEEDS = 0, 6, [1]          # replaced by push_ideas.py
SEC = 112
CO = ['--coarse', '0,90,180,270']   # the solver ignores it when the test fixes the rotations
VARS = {v: ['--sym', '--compact', '--fast', '--race', '--ends'] + CO for v in ('all23',)}
ENV = {'all23': {'BIG': '0.12,0.78,1', 'PAT': '10', 'SZLO': '0.02', 'SZHI': '0.1', 'BIGMV': '0.7', 'EDGE': '1', 'SIMPL': '0.0002', 'VAC': '0.3', 'VACLP': '1'}}
TIME = {'all23': 292}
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
# How does each start develop? 88 s of starts only, then the best 16 blocks are refined for 25 s each, seven times with other settings or seeds
os.makedirs(f'{W}/blk', exist_ok=True)
for seed in SEEDS:
    for k, name in enumerate(files):
        f = f'{root}/tests/{name}'; b = f'{W}/blk/{name[:-5]}_{seed}.json'; r = dict(file=name, seed=seed)
        try:
            c = ['--threads', str(TH), '--seed', str(seed), '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--out', '/tmp/o.json']
            p = subprocess.run([exe, f, '--mode', 'periodic', '--time', '92'] + c, capture_output=True, text=True, timeout=200, env=dict(os.environ, HOPAT='1', SAVEBLK=b, BIG='0.12,0.78,1'))
            bl = json.load(open(b)); r['blocks'] = [(x['k'], x['w']) for x in bl]
            p = subprocess.run([exe, f, '--mode', 'accept', '--blocks', b, '--nb', '16', '--hop', '25'] + c, capture_output=True, text=True, timeout=1200)
            r['acc'] = [[float(y) for y in l.split()[1:]] for l in p.stdout.splitlines() if l.startswith('ACC')]; r['err'] = p.stderr[-300:]
        except Exception as e: r['error'] = repr(e)[:300]
        out.write(json.dumps(r) + '\n'); out.flush()
        a = r.get('acc') or [[0, 0]]; print(seed, k + 1, '/', len(files), name, 'blocks', len(a), 'first', a[0], r.get('error'), f'{(time.time() - T0) / 60:.1f} min', flush=True)
