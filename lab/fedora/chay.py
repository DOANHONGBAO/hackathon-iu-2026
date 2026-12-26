# venv/bin/python chay.py KIEU [SEED] [FILE ...]
# KIEU: thu (1 file, 30 giay) | 2p | 5p | luat (dung som, toi da 10 phut moi file)
# Ket qua ghi vao ketqua/KIEU_SEED/ ; chay lai cung lenh thi lam tiep cac file con thieu.
import sys, os, json, time, re, shutil, subprocess
os.chdir(os.path.dirname(os.path.abspath(__file__)))
kind = sys.argv[1] if len(sys.argv) > 1 else 'thu'
seed = int(sys.argv[2]) if len(sys.argv) > 2 else 1
secs = {'thu': 30, '2p': 112, '5p': 292, 'luat': 292}[kind]
files = sys.argv[3:] or (['000129'] if kind == 'thu' else open('bench/files20.txt').read().split() + open('bench/files20b.txt').read().split())
threads = os.cpu_count()
out = f'ketqua/{kind}_{seed}'; os.makedirs(out, exist_ok=True); log = f'{out}/runs.jsonl'
env = dict(os.environ, BIG='0.12,0.78,1', PAT='10', SZLO='0.02', SZHI='0.1', BIGMV='0.7', EDGE='1', SIMPL='0.0002', VAC='0.3', VACLP='1')
if kind == 'luat': env.update(STOPAT='0.6', STOPGAP='1')
rows = [json.loads(l) for l in open(log)] if os.path.exists(log) else []
util = sets = 0; done = 0
for f in files:
    p = f'data/set_{f}.json'; V = [r for r in rows if r['f'] == f]
    def more():
        if not V: return True
        if kind != 'luat': return False
        v = [r for r in V if r['valid']]
        if not v: return len(V) < 2
        if not all(r['block'] for r in v): return False
        b = max(v, key=lambda r: r['n']); area = b['util'] * 9e6 / b['n']
        room = 100 * (9e4 * max(r["block"] for r in v) / area / (b["n"] + 1) - 1)
        return room > -1 and sum(r['sec'] for r in V) + 292 <= 620
    while more():
        o = f'{out}/{f}_{len(V)+1}.json'; t = time.time()
        c = subprocess.run([os.path.abspath('solver/target/release/rapxep'), p, '--mode', 'periodic', '--time', str(secs), '--threads', str(threads), '--seed', str(seed + 100 * len(V)),
            '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--ends', '--out', o], capture_output=True, text=True, env=env)
        if c.returncode: sys.exit(f'{f}: loi {c.stderr[-500:]}')
        j = json.loads(c.stdout.strip().splitlines()[-1])
        ok = json.loads(subprocess.run([sys.executable, 'bench/validate.py', p, o], capture_output=True, text=True).stdout)
        r = dict(f=f, run=len(V)+1, n=ok['n'] if ok['valid'] else 0, util=ok['util'] if ok['valid'] else 0, valid=ok['valid'], sec=round(time.time()-t, 1),
                 block=max([float(x) for x in re.findall(r'k\d+ ([\d.]+)%', j.get('log', ''))], default=0))
        V.append(r); open(log, 'a').write(json.dumps(r) + '\n')
    b = max(V, key=lambda r: r['n']); shutil.copyfile(f"{out}/{f}_{b['run']}.json", f'{out}/{f}_best.json')
    util += 100 * b['util']; sets += b['n']; done += 1
    print(f"{f}: {b['n']} bo, {100*b['util']:.2f} %, hop le {b['valid']} | {done} file: trung binh {util/done:.2f} %, {sets} bo", flush=True)
