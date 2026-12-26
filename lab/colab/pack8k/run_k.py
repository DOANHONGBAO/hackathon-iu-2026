# block size of the starts: files with few sets, the usual list against 2 sets only
import glob, os, re, subprocess
R = '/content/spade_k'; EXE = f'{R}/v4/target/release/rapxep'; P = f'{R}/results_colab.jsonl'
A = ['--mode', 'periodic', '--time', '112', '--threads', '2', '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--ends', '--out', '/tmp/x.json']
for s in (1, 2):
    for n in '000588 000113 000577 000438 000864 000310 000500 000697 000888 000212'.split():
        for v in ('0,0,2,0', '0'):
            p = subprocess.run([EXE, f'{R}/tests/set_{n}.json', '--seed', str(s)] + A, capture_output=True, text=True, env=dict(os.environ, KS=v))
            d = [(float(x[1]), x[0]) for x in re.findall(r'k(\d+) ([\d.]+)%', p.stdout)]; m = re.search(r'"n":(\d+)', p.stdout); b = max(d, default=(0, 0))
            open(P, 'a').write(f'set_{n} {v} s{s} n {m and m[1]} best k{b[1]} {b[0]}\n'); print(n, v, flush=True)
