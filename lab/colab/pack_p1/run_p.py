# half of the starts with one set and no half turn, files with a medium number of sets
import glob, os, re, subprocess
R = '/content/spade_p'; EXE = f'{R}/v4/target/release/rapxep'; P = f'{R}/results_colab.jsonl'
A = ['--mode', 'periodic', '--time', '112', '--threads', '2', '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--ends', '--out', '/tmp/x.json']
for s in (1, 2):
    for f in sorted(glob.glob(f'{R}/tests/*.json')):
        for v in ('0,0,2,0', '0,p1'):
            p = subprocess.run([EXE, f, '--seed', str(s)] + A, capture_output=True, text=True, env=dict(os.environ, KS=v))
            m = re.search(r'"n":(\d+)', p.stdout); d = max([(float(x[1]), x[0]) for x in re.findall(r'k(\d+) ([\d.]+)%', p.stdout)] or [(0, 0)])
            open(P, 'a').write(f'{os.path.basename(f)[:10]} {v} s{s} n {m and m[1]} best k{d[1]} {d[0]}\n')
