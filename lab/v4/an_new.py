# python an_new.py ROUND : a one-arm round against the runs 'no' of r38 (seeds 5,6) and r40 (seeds 9,10)
import json,glob,sys,statistics as S
def L(r): return [json.loads(l) for p in glob.glob(f'kaggle/real/results/spade-ideas-r{r}-*/*.jsonl') for l in open(p)]
O={(x['file'],x['seed']):x for x in L(38)+L(40) if x['arm']=='no'}; X=L(sys.argv[1]); print('r'+sys.argv[1],len(X),'runs, errors',sum('util' not in x for x in X))
for sd in ((9,10),(5,6),(5,6,9,10)):
    R={(x['file'],x['seed']):x for x in X if x['seed'] in sd and 'util' in x}; K=[k for k in R if k in O]; e=len(K)**.5
    if len(K)<2: continue
    d=[100*(R[k]['util']-O[k]['util']) for k in K]; b=[100*(R[k]['dens'][0][1]-O[k]['dens'][0][1]) for k in K]
    print(sd,len(K),'score %.2f against %.2f, sets %d against %d, diff %+.2f +- %.2f, block %+.2f +- %.2f'%(100*S.mean(R[k]['util'] for k in K),100*S.mean(O[k]['util'] for k in K),sum(R[k]['n'] for k in K),sum(O[k]['n'] for k in K),S.mean(d),S.stdev(d)/e,S.mean(b),S.stdev(b)/e),'valid',sum('"valid": true' in R[k]['valid'] for k in K))
