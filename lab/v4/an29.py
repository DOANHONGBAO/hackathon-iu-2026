# blocks with one pair of a type too many + blocks with one pair too few, against exact blocks; the type is picked on one seed and judged on the other
import json,glob,collections as C,statistics as S
R=[json.loads(l) for p in glob.glob('kaggle/real/results/spade-ideas-r29-*/results_*.jsonl') for l in open(p)]
W={}
for r in R:
    if r.get('blocks'): W[r['file'],r['type'],r['sign'],r['seed']]=(min(w/k for k,w in r['blocks']),r['area'])
print(len(R),'runs',sum('error' in r for r in R),'errors')
files=sorted({k[0] for k in W}); den=lambda *v: sum(a for _,a in v)/sum(w for w,_ in v)/15
base={f:[den(W[f,-1,0,s]) for s in (1,101,2,102) if (f,-1,0,s) in W] for f in files}
allm=[];held=[];B=[]
for f in files:
    b=S.mean(base[f]); ty=sorted({k[1] for k in W if k[0]==f and k[1]>=0}); m={}
    for t in ty:
        for s in (1,2):
            if (f,t,1,s) in W and (f,t,-1,s) in W: m[t,s]=den(W[f,t,1,s],W[f,t,-1,s])-b
    allm+=m.values(); h=[]
    for s in (1,2):
        c=[t for t in ty if (t,s) in m and (t,3-s) in m]
        if c: t=max(c,key=lambda t:m[t,s]); h.append(m[t,3-s])
    held+=[S.mean(h)] if h else []; B+=[x-b for x in base[f]]
    print(f[4:10],'exact %.2f (%s)'%(b,' '.join('%.2f'%x for x in base[f])),'| mixed minus exact by type',' '.join('%d:%+.2f/%+.2f'%(t,m.get((t,1),9),m.get((t,2),9)) for t in ty),'| picked, other seed',' '.join('%+.2f'%x for x in h))
q=lambda v:'%+.3f +- %.3f'%(S.mean(v),S.stdev(v)/len(v)**.5)
print('all types',q(allm),'sd %.2f'%S.stdev(allm),'| picked type on the other seed',q(held),'(files',len(held),') | sd of exact runs %.2f'%S.stdev(B))
