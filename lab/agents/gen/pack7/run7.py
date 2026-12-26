# many starts hopped for different times, to choose a schedule offline
import glob, os, subprocess
R = '/content/gen_a'; EXE = f'{R}/v4/target/release/rapxep'; P = f'{R}/results_colab.jsonl'
done = {l.split()[0] for l in open(P)} if os.path.exists(P) else set()
for n in ['set_000257', 'set_000532', 'set_000345', 'set_000158', 'set_000335', 'set_000236']:
    if n in done: continue
    p = subprocess.run([EXE, f'{R}/tests/{n}.json', '--mode', 'periodic', '--time', '290', '--threads', str(os.cpu_count()), '--seed', '5', '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--ends', '--out', '/tmp/x.json'], capture_output=True, text=True, env=dict(os.environ, POOL='12'))
    open(P, 'a').write(''.join(f'{n} {l}\n' for l in p.stderr.splitlines() if 'POOL' in l or 'panic' in l)); print(n, os.cpu_count(), flush=True)
