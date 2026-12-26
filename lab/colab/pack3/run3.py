# v4 on Colab (2 vCPU): compaction on/off, paired, 224 s per run to match the CPU budget of 4 threads x 112 s
import json, os, subprocess, sys, time
R = '/content/spade_c'; EXE = f'{R}/v4/target/release/rapxep'; SEED = 1; SEC = 292; TH = os.cpu_count()
VARS = {'fast': ['--sym', '--coarse', '0,90,180,270', '--compact', '--fast'], 'hop': ['--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race']}
files = [f for f in open(f'{R}/tests.txt').read().split() if f.startswith('set')]; P = f'{R}/results_colab.jsonl'
done = {(d['file'], d['version']) for d in map(json.loads, open(P))} if os.path.exists(P) else set()
for k, n in enumerate(files):
    f = f'{R}/tests/{n}'; vs = list(VARS); vs = vs[k % 2:] + vs[:k % 2]
    for v in vs:
        if (n, v) in done: continue
        o = f'/tmp/{v}.json'; t = time.time()
        try:
            if os.path.exists(o): os.remove(o)
            p = subprocess.run([EXE, f, '--mode', 'periodic', '--time', str(SEC), '--threads', str(TH), '--seed', str(SEED), '--out', o] + VARS[v], capture_output=True, text=True, timeout=SEC + 60)
            r = json.loads(p.stdout.strip().splitlines()[-1]); r['check'] = json.loads(subprocess.run([sys.executable, f'{R}/validate.py', f, o], capture_output=True, text=True).stdout)
        except Exception as e: r = {'error': repr(e)[:300]}
        r.update(file=n, version=v, seed=SEED, wall=round(time.time() - t, 2), threads=TH, rotations=json.load(open(f)).get('rotations') or [])
        open(P, 'a').write(json.dumps(r) + '\n'); print(k, n, v, r.get('n'), r.get('check', {}).get('valid'), r.get('error', ''), flush=True)
