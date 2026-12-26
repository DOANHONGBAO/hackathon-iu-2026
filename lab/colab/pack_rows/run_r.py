# strips in rows of their own against the usual run, the ten files with the best estimate
import os, re, subprocess
R = '/content/spade_r'; EXE = f'{R}/v4/target/release/rapxep'; P = f'{R}/results_colab.jsonl'
A = ['--mode', 'periodic', '--time', '112', '--threads', '2', '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--ends', '--out', '/tmp/x.json']
for s in (2, 3):
    for n in '000195 000335 000592 000450 000713 000274 000587 000308 000439 000707'.split():
        for v in ('1e9', '0.05'):
            p = subprocess.run([EXE, f'{R}/tests/set_{n}.json', '--seed', str(s), '--rows', v] + A, capture_output=True, text=True)
            m = re.search(r'"n":(\d+)', p.stdout); b = max([float(x) for x in re.findall(r'k\d+ ([\d.]+)%', p.stdout)] or [0])
            open(P, 'a').write(f'set_{n} rows{v} s{s} n {m and m[1]} block {b}\n')
