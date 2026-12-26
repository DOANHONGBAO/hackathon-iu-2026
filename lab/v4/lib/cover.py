# how close is the nearest solved file when N files are solved in advance, and how many generated files would be needed to get closer
import json,glob,time,numpy as np,tmpl
from multiprocessing import Pool
from choose import ld
def dist(a): f,G=a; F=ld(f); return f,[tmpl.match(F,g)[0] for n,g in G if n!=f]
if __name__=='__main__':
    t=time.time(); T=list(json.load(open('near20.json'))); ids=[f'{i:06d}' for i in range(1000)]
    with Pool(2) as P:
        G=[(n,g) for n,g in zip(ids,P.map(ld,ids,chunksize=25)) if n not in T]; D=dict(P.imap_unordered(dist,[(f,G) for f in T]))
    json.dump({f:np.round(D[f],4).tolist() for f in T},open('dist20.json','w')); rng=np.random.default_rng(0); Ns=[30,60,120,245,490,980]; M=[]
    for N in Ns: M.append([np.mean([min(rng.choice(D[f],N,replace=False)) for _ in range(200)]) for f in T])
    M=np.array(M); print('N, mean of the nearest mismatch, best and worst file'); [print(N,'%.3f  %.3f  %.3f'%(m.mean(),m.min(),m.max())) for N,m in zip(Ns,M)]
    s=np.polyfit(np.log(Ns[2:]),np.log(M[2:].mean(1)),1); print('mismatch ~ N^%.3f'%s[0]); 
    for d in (.2,.1,.05): print('needed for a mean mismatch of',d,'%.1e files'%np.exp((np.log(d)-s[1])/s[0]))
    print('types per file',np.mean([len(g['P']) for _,g in G]),round(time.time()-t),'s')
