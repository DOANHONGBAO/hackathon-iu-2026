# How close must a file solved in advance be? Every test file gets variants whose pieces are stretched by 0, 2, 5 and 12 %; the variants are solved for 15 minutes and their layouts are the first starts for the test file. Kaggle CPU.
import glob, json, os, re, shutil, subprocess, sys, time
SHARD, SHARDS, SEEDS = 0, 6, [1]          # replaced by push_ideas.py
SEC, LSEC, EPS = 292, 900, (0, .02, .05, .12)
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
mine = open(f'{root}/tests.txt').read().split()[SHARD::SHARDS]
out = open(f'{W}/results_{SHARD}.jsonl', 'a'); lib = open(f'{W}/library_{SHARD}.jsonl', 'a')
def run(path, sec, seed, env, extra=(), o='/tmp/o.json'):
    if os.path.exists(o): os.remove(o)
    return subprocess.run([exe, path, '--mode', 'periodic', '--time', str(sec), '--threads', str(TH), '--seed', str(seed), '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', *extra, '--out', o],
                          capture_output=True, text=True, timeout=sec + 90, env=dict(os.environ, **E, **env))
def say(*a): print(*a, f'{(time.time() - T0) / 60:.1f} min', flush=True)
def variant(path, eps, rng, o):
    I = json.load(open(path))
    for p in I['pieces']:
        v = np.array(p['vertices'], float); a = tmpl.piece(v)['phi']; R = np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]]); p['vertices'] = ((v @ R.T * np.exp(eps * rng.standard_normal(2))) @ R).round(4).tolist()
    json.dump(I, open(o, 'w'))
for f in mine:
    path = f'{root}/tests/{f}'; F = tmpl.load(path); rng = np.random.default_rng(int(re.sub(r'\D', '', f))); L = {}
    for e in EPS:
        gp = f'/tmp/var_{e}.json'
        try:
            variant(path, e, rng, gp); G = tmpl.load(gp); v = tmpl.match(F, G)[0]; run(gp, LSEC, 1, dict(ONLYBLK='/tmp/b.json')); b = json.load(open('/tmp/b.json')); os.remove('/tmp/b.json')
            lib.write(json.dumps(dict(file=f, eps=e, miss=v, inst=json.load(open(gp)), blocks=b[:4])) + '\n'); lib.flush(); L[e] = []
            for x in b[:3]:
                d = x['k'] * G['area'] / x['w'] / 1500
                for q in (d * (1 - v / 2) - .004, .78):
                    s = tmpl.carry(F, G, x, H, rng, q)
                    if s and s[0]['pls']: s[0].update(src=e, src_dens=d, miss=v, dens=q); L[e].append(s[0])
            say('  variant', f, e, 'mismatch', round(v, 4), 'solved', [round(100 * x['k'] * G['area'] / x['w'] / 1500, 2) for x in b[:3]], 'starts', len(L[e]))
        except Exception as x: say('  variant', f, e, repr(x)[:300])
    for i, seed in enumerate(SEEDS):
        for arm in (['no'] + list(L))[::1 if i % 2 == 0 else -1]:
            r = dict(file=f, seed=seed, arm=str(arm), starts=[(x['k'], round(x['src_dens'], 5), round(x['miss'], 4), round(x['dens'], 4)) for x in L.get(arm, [])])
            try:
                if arm != 'no': json.dump(L[arm], open('/tmp/lib.json', 'w'))
                p = run(path, SEC, seed, dict(SAVEBLK='/tmp/s.json', **({} if arm == 'no' else dict(LIB='/tmp/lib.json'))), ['--ends'])
                j = json.loads(p.stdout.strip().splitlines()[-1]); r.update(n=j['n'], util=j['util'], log=j['log'])
                b = json.load(open('/tmp/s.json')); r['dens'] = [(x['k'], round(x['k'] * F['area'] / x['w'] / 1500, 5)) for x in b][:6]
                r['valid'] = subprocess.run([sys.executable, f'{root}/validate.py', path, '/tmp/o.json'], capture_output=True, text=True).stdout.strip()[-300:]
            except Exception as e: r['error'] = repr(e)[:300]
            out.write(json.dumps(r) + '\n'); out.flush()
            say(f, seed, arm, 'n', r.get('n'), f"{100 * r.get('util', 0):.2f}", 'block', r.get('dens', [None])[0], (re.findall(r'best starts \[[^\]]*\]', r.get('log', '')) or [''])[-1], '"valid": true' in r.get('valid', ''), r.get('error', ''))
