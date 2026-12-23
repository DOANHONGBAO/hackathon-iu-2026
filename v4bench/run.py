"""Runs the v4 solver for 292 s on every file in tests/ with all CPUs, checks each layout with validate.py and appends one line per file to
results.jsonl. Resumable: files already in results.jsonl are skipped."""
import glob, json, os, subprocess, sys, time
R = os.path.dirname(os.path.abspath(__file__)); EXE = f'{R}/target/release/rapxep'; P = f'{R}/results.jsonl'; TH = os.cpu_count(); SEC = 292
done = {json.loads(l)['file'] for l in open(P)} if os.path.exists(P) else set()
for f in sorted(glob.glob(f'{R}/tests/*.json')):
    n = os.path.basename(f)
    if n in done: continue
    t = time.time(); o = '/tmp/out.json'
    if os.path.exists(o): os.remove(o)
    try:
        p = subprocess.run([EXE, f, '--mode', 'periodic', '--time', str(SEC), '--threads', str(TH), '--seed', '1', '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--ends', '--out', o], capture_output=True, text=True, timeout=SEC + 60)
        r = json.loads(p.stdout.strip().splitlines()[-1]); r['check'] = json.loads(subprocess.run([sys.executable, f'{R}/validate.py', f, o], capture_output=True, text=True).stdout)
    except Exception as e: r = {'error': repr(e)[:300]}
    r.update(file=n, version='symhop', seed=1, wall=round(time.time() - t, 2), threads=TH)
    open(P, 'a').write(json.dumps(r) + '\n'); print(n, r.get('n'), r.get('util'), (r.get('check') or {}).get('valid'), r.get('error', ''), flush=True)
