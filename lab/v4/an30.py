import json,glob,math,statistics as S,collections as C
D=C.defaultdict(dict); E=0
for p in glob.glob('kaggle/real/results/spade-ideas-r30-*/results_*.jsonl'):
    for l in open(p):
        r=json.loads(l); E+='error' in r
        if 'error' not in r: D[r['file'],r['seed']][r['version']]=r
P=[v for v in D.values() if len(v)==2]
for k in ('starts','hops'):
    d=[math.log(v['pgo'][k]/v['base'][k]) for v in P if v['pgo'][k] and v['base'][k]]; print(k,'ratio %.3f +- %.3f'%(math.exp(S.mean(d)),S.stdev(d)/len(d)**.5),'pairs',len(d))
d=[100*(v['base']['w']/v['pgo']['w']-1) for v in P]; print('density gain %% %.2f +- %.2f'%(S.mean(d),S.stdev(d)/len(d)**.5),'errors',E)
