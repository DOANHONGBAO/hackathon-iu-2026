# 20 random test files (none of the files used for tuning) and, for each, the solved-in-advance files whose layout should carry over best
import glob, json, os, random, sys, time
from multiprocessing import Pool
import tmpl
D = '../../../data/extracted/ITHackathon-main/train/'
def ld(n): return tmpl.load(D + f'set_{n}.json')
def near(a): f, G = a; F = ld(f); r = sorted((tmpl.match(F, g)[0], n) for n, g in G if n != f); return f, r[:12]
if __name__ == '__main__':
    used = set(); 
    for p in ('../../../bench/files20.txt', '../../../bench/files20b.txt', '../t8files.txt'):
        if os.path.exists(p): used |= {x.strip().replace('set_', '').replace('.json', '')[-6:] for x in open(p).read().split()}
    ids = [f'{i:06d}' for i in range(1000)]; random.seed(20261224); test = sorted(random.sample([i for i in ids if i not in used], 20)); t = time.time()
    with Pool(3) as P:
        G = list(zip(ids, P.map(ld, ids, chunksize=20))); G = [(n, g) for n, g in G if n not in test]; print('loaded', round(time.time() - t, 1), 's; tuned files left out', len(used), flush=True)
        R = dict(P.imap_unordered(near, [(f, G) for f in test]))
    json.dump({f: [(n, round(v, 4)) for v, n in R[f]] for f in test}, open('near20.json', 'w'), indent=0); print(round(time.time() - t, 1), 's')
    for f in test: print(f, [f'{n}:{v:.2f}' for v, n in R[f][:8]])
