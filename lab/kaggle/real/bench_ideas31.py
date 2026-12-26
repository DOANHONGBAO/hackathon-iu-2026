# SPaDe, repeat with fresh seeds and twice the time on the files where it looked best: do blocks with one pair of a piece type too many, balanced by blocks with one pair too few, pack denser than exact blocks? Kaggle CPU.
import glob, json, os, shutil, subprocess, sys, time
SHARD, SHARDS, SEEDS = 0, 6, [1]          # replaced by push_ideas.py
SEC = 90
E = {'BIG': '0.12,0.78,1', 'PAT': '10', 'SZLO': '0.02', 'SZHI': '0.1', 'BIGMV': '0.7', 'EDGE': '1', 'SIMPL': '0.0002'}
T0 = time.time(); W = '/kaggle/working'
def sh(c): print('$', c[:150], flush=True); subprocess.run(c, shell=True, check=True)
root = os.path.dirname(next(p for p in glob.glob('/kaggle/input/**/tests.txt', recursive=True)))
sh('lscpu | grep -E "Model name|^CPU\\(s\\)|Thread"')
sh('curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal --default-toolchain nightly-2026-12-16')
B = '/tmp/v4'; shutil.copytree(f'{root}/v4', B)
sh(f'cd {B} && RUSTFLAGS="-C target-cpu=native" ~/.cargo/bin/cargo build --release --locked --features simd 2>&1 | tail -3')
exe = f'{B}/target/release/rapxep'; TH = os.cpu_count()
def area(v): return abs(sum(v[i - 1][0] * v[i][1] - v[i][0] * v[i - 1][1] for i in range(len(v)))) / 2
PICK = {'000410': (4, 0), '000801': (1, 10), '000810': (0, 1), '000924': (3, 2), '000129': (10, 6)}   # types chosen on round 29 (seeds 1, 2)
jobs = []
for seed in SEEDS:
    for f, ty in PICK.items():
        name = f'set_{f}.json'; d = json.load(open(f'{root}/tests/{name}')); a = [area(p['vertices']) for p in d['pieces']]; S = sum(x * p['quantity'] for x, p in zip(a, d['pieces']))
        jobs += [(name, seed, -1, 0, S), (name, seed + 100, -1, 0, S)] + [(name, seed, t, s, S + s * a[t]) for t in ty for s in (1, -1)]
mine = jobs[SHARD::SHARDS]; out = open(f'{W}/results_{SHARD}.jsonl', 'a')
for n, (name, seed, t, s, S) in enumerate(mine):
    d = json.load(open(f'{root}/tests/{name}'))
    if t >= 0: d['pieces'][t]['quantity'] += s; d['pieces'] = [p for p in d['pieces'] if p['quantity'] > 0]
    json.dump(d, open('/tmp/i.json', 'w')); r = dict(file=name, seed=seed, type=t, sign=s, area=S)
    try:
        p = subprocess.run([exe, '/tmp/i.json', '--mode', 'periodic', '--time', str(SEC), '--threads', str(TH), '--seed', str(seed), '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--out', '/tmp/o.json'],
                           capture_output=True, text=True, timeout=SEC + 60, env=dict(os.environ, ONLYBLK='/tmp/b.json', **E))
        r['blocks'] = [(x['k'], x['w']) for x in json.load(open('/tmp/b.json'))][:8]; os.remove('/tmp/b.json')
    except Exception as e: r['error'] = repr(e)[:300]
    out.write(json.dumps(r) + '\n'); out.flush()
    b = r.get('blocks'); print(n + 1, '/', len(mine), name, seed, t, s, f'{max(k * S / w / 15 for k, w in b):.2f}' if b else r.get('error'), f'{(time.time() - T0) / 60:.1f} min', flush=True)
