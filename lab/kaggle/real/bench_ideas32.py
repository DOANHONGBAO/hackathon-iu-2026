# SPaDe with a library: layouts solved in advance for similar training files (matched by piece shape) as extra starts. 20 random files not used for tuning; the test files are never in the library. Kaggle CPU.
import glob, json, os, re, shutil, subprocess, sys, time
SHARD, SHARDS, SEEDS = 0, 6, [1]          # replaced by push_ideas.py
SEC, LSEC, NEAR, TOP = 292, 75, 8, 2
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
near = json.load(open(f'{B}/lib/near20.json')); mine = sorted(near)[SHARD::SHARDS]
out = open(f'{W}/results_{SHARD}.jsonl', 'a'); lib = open(f'{W}/library_{SHARD}.jsonl', 'a')
def run(path, sec, seed, env, extra=(), o='/tmp/o.json'):
    if os.path.exists(o): os.remove(o)
    return subprocess.run([exe, path, '--mode', 'periodic', '--time', str(sec), '--threads', str(TH), '--seed', str(seed), '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', *extra, '--out', o],
                          capture_output=True, text=True, timeout=sec + 90, env=dict(os.environ, **E, **env))
def say(*a): print(*a, f'{(time.time() - T0) / 60:.1f} min', flush=True)
for f in mine:
    path = f'{root}/tests/set_{f}.json'; F = tmpl.load(path); rng = np.random.default_rng(0); L = [[] for _ in range(TOP)]
    for g, v in near[f][:NEAR]:
        gp = f'{root}/tests/set_{g}.json'; G = tmpl.load(gp)
        try:
            run(gp, LSEC, 1, dict(ONLYBLK='/tmp/b.json')); b = json.load(open('/tmp/b.json')); os.remove('/tmp/b.json')
            lib.write(json.dumps(dict(file=g, blocks=b[:4])) + '\n'); lib.flush(); done = 0
            for x in b:
                s = tmpl.carry(F, G, x, H, rng, .78) if done < TOP else None
                if s and s[0]['pls']: s[0].update(src=g, src_dens=x['k'] * G['area'] / x['w'] / 1500, miss=v); L[done].append(s[0]); done += 1
            say('  library', f, '<-', g, v, f'{b[0]["k"] * G["area"] / b[0]["w"] / 15:.2f}', 'used', done)
        except Exception as e: say('  library', f, '<-', g, repr(e)[:200])
    L = sum(L, []); json.dump(L, open('/tmp/lib.json', 'w'))
    for i, seed in enumerate(SEEDS):
        for arm in (('no', 'lib') if i % 2 == 0 else ('lib', 'no')):
            r = dict(file=f, seed=seed, arm=arm, starts=[(x['src'], x['k'], round(x['src_dens'], 4), x['miss']) for x in L])
            try:
                p = run(path, SEC, seed, dict(SAVEBLK='/tmp/s.json', **(dict(LIB='/tmp/lib.json') if arm == 'lib' else {})), ['--ends'])
                j = json.loads(p.stdout.strip().splitlines()[-1]); r.update(n=j['n'], util=j['util'], log=j['log'])
                b = json.load(open('/tmp/s.json')); r['dens'] = [(x['k'], round(x['k'] * F['area'] / x['w'] / 1500, 5)) for x in b][:6]
                r['valid'] = subprocess.run([sys.executable, f'{root}/validate.py', path, '/tmp/o.json'], capture_output=True, text=True).stdout.strip()[-300:]
            except Exception as e: r['error'] = repr(e)[:300]
            out.write(json.dumps(r) + '\n'); out.flush()
            say(f, seed, arm, 'n', r.get('n'), f"{100 * r.get('util', 0):.2f}", 'block', r.get('dens', [None])[0], (re.findall(r'best starts \[[^\]]*\]', r.get('log', '')) or [''])[-1], '"valid": true' in r.get('valid', ''), r.get('error', ''))
