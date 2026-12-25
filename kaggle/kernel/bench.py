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
def part(f, spec):
    """The file with fewer types, ranked by their area in one set: only2 = one piece of the second largest type, rest2 = all but the two largest types."""
    j = json.load(open(f)); m = int(spec[4:])
    def area(p):
        v = p.get('vertices'); a = abs(sum(x[0] * y[1] - x[1] * y[0] for x, y in zip(v, v[1:] + v[:1]))) / 2 if v else 3.141592653589793 * p['radius'] ** 2
        return a * p['quantity']
    r = sorted(j['pieces'], key=area, reverse=True); total = sum(map(area, r))
    j['pieces'] = [dict(r[m - 1], quantity=1)] if spec[:4] == 'only' else r[m:]
    share = (area(r[m - 1]) if spec[:4] == 'only' else sum(map(area, r[m:]))) / total
    o = f'/tmp/{spec}/{os.path.basename(f)}'; os.makedirs(os.path.dirname(o), exist_ok=True); json.dump(j, open(o, 'w')); return o, share
for k, i in enumerate(CFG['ids']):
    if time.time() - T0 > HOURS * 3600: print('time guard, files done:', k); break
    f = f'{train}/set_{i:06d}.json'
    for seed in CFG['seeds'] if not CFG.get('lab') else []:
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
    # lab: one set of blocks per file and seed, then every variant works on these same blocks for SEC seconds: their fabric ends or the block search itself
    for seed in CFG['seeds'] if CFG.get('lab') else []:
        blk = '/tmp/blocks.json'; a = [exe, f, '--rot', CFG['rot'], '--threads', str(TH), '--seed', str(seed)]
        if os.path.exists(blk): os.remove(blk)
        if CFG['lab_method'] != 'fresh': subprocess.run([*a, '--mode', 'periodic', '--time', str(CFG['lab']), '--out', '/tmp/o.json', '--blocks-only', *CFG['block_args']], capture_output=True, env={**os.environ, 'SAVEBLK': blk}, timeout=300)
        for name, v in CFG['variants'].items():
            env = v.get('env', {}); t = time.time(); sec = min(SEC, v.get('seconds', SEC)); share = 1.0
            try:
                if 'part' in v: a[1], share = part(f, v['part'])
                else: a[1] = f
                p = subprocess.run([*a, '--mode', 'ends', '--method', CFG['lab_method'], '--blocks', blk, '--margins', '1.5', '--time', str(sec), '--out', '/tmp/o.json', '--fast', *v.get('lab_args', [])], capture_output=True, text=True, timeout=sec + 90, env={**os.environ, **env})
                r = json.loads(p.stdout)
                if 'CMPLOG' in env: r['stderr'] = '\n'.join(l for l in p.stderr.splitlines() if not l.startswith(('SHORTEN', 'COMPACT', 'RESOLVE')))
            except Exception as e: r = {'file': os.path.basename(f), 'error': (repr(e) + p.stderr[-300:])[:600]}
            r.update(variant=name, seed=seed, share=share, wall=round(time.time() - t, 2), bundle=bundle); out.write(json.dumps(r) + '\n'); out.flush()
            print(k + 1, '/', len(CFG['ids']), f'{(time.time() - T0) / 3600:.2f} h', i, name, r.get('trace', [[0, r.get('error')]])[-1], flush=True)
