# SPaDe: does a build guided by a profile of real runs (PGO) do more work per second? Same source, same files and seeds, Kaggle CPU.
import glob, json, os, re, shutil, subprocess, sys, time
SHARD, SHARDS, SEEDS = 0, 6, [1]          # replaced by push_ideas.py
SEC = 40
E = {'BIG': '0.12,0.78,1', 'PAT': '10', 'SZLO': '0.02', 'SZHI': '0.1', 'BIGMV': '0.7', 'EDGE': '1', 'SIMPL': '0.0002', 'VAC': '0.3', 'VACLP': '1'}
T0 = time.time(); W = '/kaggle/working'
def sh(c): print('$', c[:200], flush=True); subprocess.run(c, shell=True, check=True)
root = os.path.dirname(next(p for p in glob.glob('/kaggle/input/**/tests.txt', recursive=True)))
sh('lscpu | grep -E "Model name|^CPU\\(s\\)|Thread"')
sh('curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal --default-toolchain nightly-2026-12-16 -c llvm-tools')
B = '/tmp/v4'; shutil.copytree(f'{root}/v4', B); TH = os.cpu_count()
files = open(f'{root}/tests.txt').read().split(); test = files[SHARD::SHARDS]; train = [f for f in files if f not in test][SHARD::5][:3]
def build(name, flags):
    sh(f'cd {B} && RUSTFLAGS="-C target-cpu=native {flags}" ~/.cargo/bin/cargo build --release --locked --features simd --target-dir /tmp/t_{name} 2>&1 | tail -2'); return f'/tmp/t_{name}/release/rapxep'
def run(exe, name, seed, sec, blocks=True):
    a = [exe, f'{root}/tests/{name}', '--mode', 'periodic', '--time', str(sec), '--threads', str(TH), '--seed', str(seed), '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--ends', '--out', '/tmp/o.json']
    p = subprocess.run(a, capture_output=True, text=True, timeout=sec + 90, env=dict(os.environ, **E, **({'ONLYBLK': '/tmp/b.json'} if blocks else {})))
    m = re.search(r'starts (\d+) .*?hops (\d+)', p.stdout); bl = json.load(open('/tmp/b.json')) if blocks else [dict(k=1, w=1)]
    return dict(starts=int(m[1]) if m else None, hops=int(m[2]) if m else None, w=min(x['w'] / x['k'] for x in bl), err=p.stderr[-200:])
base = build('base', ''); gen = build('gen', '-Cprofile-generate=/tmp/pgo')
for f in train: print('profile', f, run(gen, f, 9, 40), flush=True); run(gen, f, 8, 60, False)
sh('$(find ~/.rustup -name llvm-profdata | head -1) merge -o /tmp/spade.profdata /tmp/pgo && ls -la /tmp/spade.profdata'); shutil.copy('/tmp/spade.profdata', f'{W}/spade_{SHARD}.profdata')
exe = {'base': base, 'pgo': build('pgo', '-Cprofile-use=/tmp/spade.profdata')}
out = open(f'{W}/results_{SHARD}.jsonl', 'a')
for seed in SEEDS:
    for i, f in enumerate(test):
        for v in ('base', 'pgo') if (i + seed) % 2 else ('pgo', 'base'):
            try: r = run(exe[v], f, seed, SEC)
            except Exception as e: r = dict(error=repr(e)[:300])
            r.update(file=f, seed=seed, version=v); out.write(json.dumps(r) + '\n'); out.flush(); print(seed, f, v, r, f'{(time.time() - T0) / 60:.1f} min', flush=True)
