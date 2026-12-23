"""Run the solver on every synthetic stress input and validate. usage: stress.py solver.exe seconds outdir(new) [rot] [solver flags ...]"""
import glob, json, os, subprocess, sys, time
from validate import check
exe, sec, out = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3]
rot = sys.argv[4] if len(sys.argv) > 4 else 'file'
os.makedirs(out)  # must be a new directory, so stale outputs can never be mistaken for results
for f in sorted(glob.glob('data/stress/*.json')):
    b = os.path.basename(f)[:-5]; o = f'{out}/{b}.json'; t = time.time()
    try:
        r = subprocess.run([exe, f, '--time', sec, '--rot', rot, '--out', o, *sys.argv[5:]], capture_output=True, text=True, timeout=float(sec) * 4)
        rc, err = r.returncode, r.stderr.strip().replace('\n', ' ')[:200]
    except subprocess.TimeoutExpired:
        rc, err = 'TIMEOUT', ''
    line = f'{b:16s} rc={rc} {time.time()-t:5.1f}s '
    if os.path.exists(o):
        c = check(json.load(open(f)), json.load(open(o)), rot)
        line += f"valid={c['valid']} n={c['n']} ub={c['ub']:.2f} util={c['util']:.3f} {c['errors'][:1]}"
    else:
        line += 'NO OUTPUT ' + err
    print(line, flush=True)
