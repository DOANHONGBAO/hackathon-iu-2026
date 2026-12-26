# r47 (time rule) against the plain five-minute runs 'no' of r38 (seeds 5,6) and r40 (seeds 9,10) on the same 20 files
import json,glob,statistics as S,collections
L=lambda r:[json.loads(l) for p in glob.glob(f'kaggle/real/results/spade-ideas-r{r}-*/*.jsonl') for l in open(p)]
P=collections.defaultdict(dict)
for x in L(38)+L(40):
    if x['arm']=='no': P[x['seed']][x['file']]=x
for s,v in sorted(P.items()): print('5 minutes, seed',s,len(v),'files %.2f %%, %d sets'%(100*S.mean(x['util'] for x in v.values()),sum(x['n'] for x in v.values())))
R=collections.defaultdict(lambda:collections.defaultdict(list)); X=L(47); print('r47 runs',len(X),'invalid',sum(not x.get('valid') for x in X),'errors',[x['error'] for x in X if 'error' in x][:3])
for x in X: R[x['seed']][x['file']].append(x)
for s,v in sorted(R.items()): print('time rule, pass',s,len(v),'files %.2f %%, %d sets, %.1f min per file, longest %.1f'%(100*S.mean(max(r['util'] for r in u) for u in v.values()),sum(max(r['n'] for r in u) for u in v.values()),S.mean(sum(r['sec'] for r in u) for u in v.values())/60,max(sum(r['sec'] for r in u) for u in v.values())/60))
F=sorted({f for v in P.values() for f in v}); d=[]
for f in F:
    a=[P[s][f] for s in P if f in P[s]]; b=[max(R[s][f],key=lambda r:r['n']) for s in R if f in R[s]]
    if a and b:
        d.append(100*(S.mean(x['util'] for x in b)-S.mean(x['util'] for x in a)))
        if {x['n'] for x in a}|{x['n'] for x in b}!={a[0]['n']}: print('  ',f,'5 min',sorted(x['n'] for x in a),'rule',sorted(x['n'] for x in b))
if len(d)>1: print('difference per file %+.2f +- %.2f'%(S.mean(d),S.stdev(d)/len(d)**.5))
