# the fourteen files closest to one more set: small removals and less patience in the refinement, full length
import glob, os, re, subprocess
R = '/content/spade_g'; EXE = f'{R}/v4/target/release/rapxep'; P = f'{R}/results_colab.jsonl'
A = ['--mode', 'periodic', '--time', '292', '--threads', '2', '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--ends', '--out', '/tmp/x.json']
for s in (1, 2):
    for f in sorted(glob.glob(f'{R}/tests/*.json')):
        for v in ('0', 'all'):
            e = dict(os.environ); e.update({} if v == '0' else {'BIG': '0.12,0.78,1', 'PAT': '10', 'SZLO': '0.02', 'SZHI': '0.1', 'BIGMV': '0.7', 'EDGE': '1', 'SIMPL': '0.0002', 'VAC': '0.3', 'VACLP': '1'})
            p = subprocess.run([EXE, f, '--seed', str(s)] + A, capture_output=True, text=True, env=e)
            m = re.search(r'"n":(\d+)', p.stdout); d = max([float(x) for x in re.findall(r'k\d+ ([\d.]+)%', p.stdout)] or [0]); st = re.findall(r'starts (\d+)', p.stdout)
            open(P, 'a').write(f'{os.path.basename(f)[:10]} {v} s{s} n {m and m[1]} best {d} starts {st[-1] if st else 0} {p.stderr[-80:].strip()!r}\n')
