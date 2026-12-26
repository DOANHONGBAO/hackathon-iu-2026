# kinds of hopping from the same block after 15 s of default hopping, 2 blocks per file
import glob, os, subprocess
R = '/content/gen_b'; EXE = f'{R}/v4/target/release/rapxep'; P = f'{R}/results_colab.jsonl'
done = {l.split()[0] for l in open(P)} if os.path.exists(P) else set()
for f in sorted(glob.glob(f'{R}/tests/*.json')):
    n = os.path.basename(f)[:-5]
    if n in done: continue
    p = subprocess.run([EXE, f, '--mode', 'block', '--k', '2', '--sym', '--coarse', '0,90,180,270', '--fast', '--time', '2', '--threads', str(os.cpu_count()), '--seed', '41', '--out', '/tmp/x.json'], capture_output=True, text=True, env=dict(os.environ, HOPT='12', WARM='15', CMPLOG='1'))
    open(P, 'a').write(''.join(f'{n} {l}\n' for l in p.stderr.splitlines() if 'HOP' in l or 'CMPSYM' in l or 'panic' in l)); print(n, flush=True)
