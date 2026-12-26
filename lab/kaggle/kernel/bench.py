# PeriNest vs Sparrow + N+1 on Kaggle (CPU). One shard of the 1000 training files (the 8 tuning files are dropped in the analysis).
import glob, json, os, random, shutil, subprocess, sys, time
SHARD, SHARDS, LIMIT = 0, 6, 0          # replaced by push.py; LIMIT > 0 = smoke test on that many files
MODES, SEC, SEED, HOURS = ['warm', 'periodic'], 112, 1, 11.2
T0 = time.time(); W = '/kaggle/working'
def sh(c): print('$', c[:150], flush=True); subprocess.run(c, shell=True, check=True)
find = lambda n: next(p for p in glob.glob('/kaggle/input/**/' + n, recursive=True))
src = os.path.dirname(find('solver/Cargo.toml')); val = find('validate.py'); train = os.path.dirname(find('set_000000.json'))
try: import shapely
except ImportError: sh(f'{sys.executable} -m pip install -q shapely')
B = '/tmp/solver'; shutil.copytree(src, B)
sh('lscpu | grep -E "Model name|^CPU\\(s\\)|Thread"')
sh('curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal --default-toolchain nightly-2026-12-16')
sh(f'cd {B} && RUSTFLAGS="-C target-cpu=native" ~/.cargo/bin/cargo build --release --locked --features simd 2>&1 | tail -5')
exe = f'{B}/target/release/rapxep'; TH = os.cpu_count()
ids = list(range(1000)); random.Random(7).shuffle(ids); ids = ids[SHARD::SHARDS]   # random order: a partial run is still a fair sample
if LIMIT: ids = ids[:LIMIT]
out = open(f'{W}/results_{SHARD}.jsonl', 'a')
for k, i in enumerate(ids):
    if time.time() - T0 > HOURS * 3600: print('time guard, files done:', k); break
    f = f'{train}/set_{i:06d}.json'
    for m in MODES:
        o = f'/tmp/{m}.json'; t = time.time()
        try:
            if os.path.exists(o): os.remove(o)
            p = subprocess.run([exe, f, '--mode', m, '--time', str(SEC), '--threads', str(TH), '--seed', str(SEED), '--out', o], capture_output=True, text=True, timeout=SEC + 60)
            wall = time.time() - t; r = json.loads(p.stdout)
            r['check'] = json.loads(subprocess.run([sys.executable, val, f, o], capture_output=True, text=True).stdout)
        except Exception as e: wall = time.time() - t; r = {'file': os.path.basename(f), 'mode': m, 'error': repr(e)[:300]}
        r.update(wall=round(wall, 2), threads=TH); out.write(json.dumps(r) + '\n'); out.flush()
    print(k + 1, '/', len(ids), f'{(time.time() - T0) / 3600:.2f} h', i, r.get('n'), flush=True)
