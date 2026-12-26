# complete runs, present schedule against halving on the hopping time
import glob, os, re, subprocess, time
R = '/content/gen_c'; EXE = f'{R}/v4/target/release/rapxep'; P = f'{R}/results_colab.jsonl'
V = {'base': {}, 'halv': dict(HALV='3,.85,3,0,2,4,8,16', PROBE='6')}
for i, n in enumerate(['000257', '000345', '000526', '000586', '000158', '000924']):
    for v in (list(V) if i % 2 else list(V)[::-1]):
        p = subprocess.run([EXE, f'{R}/tests/set_{n}.json', '--mode', 'periodic', '--time', '292', '--threads', '2', '--seed', '1', '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--ends', '--out', '/tmp/x.json'], capture_output=True, text=True, env=dict(os.environ, **V[v]))
        d = [float(x) for x in re.findall(r'k\d+ ([\d.]+)%', p.stdout)]; m = re.search(r'"n":(\d+)', p.stdout)
        open(P, 'a').write(f'set_{n} {v} n {m and m[1]} best {max(d, default=0)}\n'); print(n, v, flush=True)
