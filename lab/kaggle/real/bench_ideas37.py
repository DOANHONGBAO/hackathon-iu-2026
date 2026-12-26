# Starts from annealed skeletons (skel.c): order, turn and height of the larger pieces, period from a table of pair distances; all pieces may lie along the cloth, tilts up to 9 degrees, blocks of 4 sets for files with 30 sets or more; the best twelve are the first starts of SPaDe. 20 random files not used for tuning. Kaggle CPU.
import glob, json, os, re, shutil, subprocess, sys, time
SHARD, SHARDS, SEEDS = 0, 6, [1]          # replaced by push_ideas.py
SEC, LSEC = 292, 20
E = {'BIG': '0.12,0.78,1', 'PAT': '10', 'SZLO': '0.02', 'SZHI': '0.1', 'BIGMV': '0.7', 'EDGE': '1', 'SIMPL': '0.0002', 'VAC': '0.3', 'VACLP': '1'}
T0 = time.time(); W = '/kaggle/working'
def sh(c): print('$', c[:150], flush=True); subprocess.run(c, shell=True, check=True)
root = os.path.dirname(next(p for p in glob.glob('/kaggle/input/**/tests.txt', recursive=True)))
sh('lscpu | grep -E "Model name|^CPU\\(s\\)|Thread"')
sh('curl -sSf https://sh.rustup.rs | sh -s -- -y -q --profile minimal --default-toolchain nightly-2026-12-16')
B = '/tmp/v4'; shutil.copytree(f'{root}/v4', B); sys.path[:0] = [f'{B}/lib', root]
sh(f'cd {B} && RUSTFLAGS="-C target-cpu=native" ~/.cargo/bin/cargo build --release --locked --features simd 2>&1 | tail -3')
import numpy as np, tmpl, skel; skel.lib()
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
        for arm in (('no', 'skel') if i % 2 == 0 else ('skel', 'no')):
            r = dict(file=f, seed=seed, arm=arm); t = time.time()
            try:
                if arm == 'skel': # the search is part of the five minutes
                    T7 = (-9., -6., -3., 0., 3., 6., 9.); big = 9e6 / F['area'] >= 30; L, x = skel.starts(path, LSEC / (1 + big), seed, chains=4, top=6 if big else 12, tilts=T7, par=TH); x = [x]
                    if big: M, y = skel.starts(path, LSEC / 2, seed, chains=4, top=6, tilts=T7, par=TH, k=4); L = [z for w in zip(L, M) for z in w] + L[len(M):] + M[len(L):]; x.append(y)
                    json.dump([dict(k=z['k'], w=z['w'], pls=z['pls']) for z in L], open('/tmp/lib.json', 'w')); r.update(skel=x, prep=round(time.time() - t, 1))
                    if i == 0: say('  skeletons', f, x, r['prep'], 's')
                p = run(path, int(SEC - (time.time() - t)), seed, dict(SAVEBLK='/tmp/s.json', **({} if arm == 'no' else dict(LIB='/tmp/lib.json'))), ['--ends'])
                j = json.loads(p.stdout.strip().splitlines()[-1]); r.update(n=j['n'], util=j['util'], log=j['log'])
                b = json.load(open('/tmp/s.json')); r['best'] = b[:2]; r['dens'] = [(x['k'], round(x['k'] * F['area'] / x['w'] / 1500, 5)) for x in b][:6]
                r['valid'] = subprocess.run([sys.executable, f'{root}/validate.py', path, '/tmp/o.json'], capture_output=True, text=True).stdout.strip()[-300:]
            except Exception as e: r['error'] = repr(e)[:300]
            out.write(json.dumps(r) + '\n'); out.flush()
            say(f, seed, arm, 'n', r.get('n'), f"{100 * r.get('util', 0):.2f}", 'block', r.get('dens', [None])[0], (re.findall(r'best starts \[[^\]]*\]', r.get('log', '')) or [''])[-1], '"valid": true' in r.get('valid', ''), r.get('error', ''))
