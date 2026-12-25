# PeriNest variants on Kaggle (CPU). push.py replaces CFG; see kaggle/push.py for the fields.
import glob, json, os, shutil, subprocess, sys, time
CFG = {}
HOURS = 11.2
T0 = time.time(); W = '/kaggle/working'
def sh(c): print('$', c[:150], flush=True); subprocess.run(c, shell=True, check=True)
find = lambda n: next(p for p in glob.glob('/kaggle/input/**/' + n, recursive=True))
bundle = open(find('BUNDLE.txt')).read().strip()
if bundle != CFG['bundle']: sys.exit(f"Dataset holds code {bundle}, this run wants {CFG['bundle']}. Wait for 'push.py data' to finish processing, then run again.")
src = os.path.dirname(find('solver/Cargo.toml')); val = find('validate.py'); train = os.path.dirname(find('set_000000.json'))
try: import shapely
except ImportError: sh(f'{sys.executable} -m pip install -q "shapely>=2,<3"')
B = '/tmp/solver'; shutil.copytree(src, B)
sh('lscpu | grep -E "Model name|^CPU\\(s\\)|Thread"')
sh('curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal --default-toolchain nightly-2026-12-16')
sh(f'cd {B} && RUSTFLAGS="-C target-cpu=native" ~/.cargo/bin/cargo build --release --locked --features {CFG.get("features", "simd")}')
exe = f'{B}/target/release/rapxep'; TH = os.cpu_count(); SEC = CFG['seconds']
out = open(f"{W}/results_{CFG['shard']}.jsonl", 'a')
for k, i in enumerate(CFG['ids']):
    if time.time() - T0 > HOURS * 3600: print('time guard, files done:', k); break
    f = f'{train}/set_{i:06d}.json'
    for seed in CFG['seeds']:
        for name, v in CFG['variants'].items():
            o = f'/tmp/{name}.json'; t = time.time(); rot = v.get('rot', CFG['rot'])
            try:
                if os.path.exists(o): os.remove(o)
                p = subprocess.run([exe, f, '--mode', v['mode'], '--rot', rot, '--time', str(SEC), '--threads', str(TH), '--seed', str(seed), '--out', o, *v.get('args', [])],
                                   capture_output=True, text=True, timeout=SEC + 60, env={**os.environ, **v.get('env', {})})
                wall = time.time() - t; r = json.loads(p.stdout); r['stderr'] = p.stderr[-2000 if 'prof' in CFG.get('features', '') else -300:]
                r['check'] = json.loads(subprocess.run([sys.executable, val, f, o, '--rot', rot], capture_output=True, text=True).stdout)
            except Exception as e: wall = time.time() - t; r = {'file': os.path.basename(f), 'mode': v['mode'], 'error': repr(e)[:300]}
            r.update(variant=name, rot=rot, seed=seed, wall=round(wall, 2), threads=TH, bundle=bundle); out.write(json.dumps(r) + '\n'); out.flush()
            print(k + 1, '/', len(CFG['ids']), f'{(time.time() - T0) / 3600:.2f} h', i, name, r.get('n', r.get('error')), flush=True)
