import re,sys
import numpy as np
exec(open('sim.py').read().split("print('mean gain")[0].replace("print(f,c","(lambda *a:0)(f,c"))
for c in 'AB':
    X=[]
    for f in F:
        v=[e['d'] for k,e in C.items() if k[0]==f and k[2]==c and 2 in e['d']]; a=np.array([[d[0],d[1],d[2]] for d in v]); X.append(a-a.mean(0))
    X=np.concatenate(X); print(c,'corr d0-d2 %.2f d1-d2 %.2f d0-d1 %.2f'%(np.corrcoef(X[:,0],X[:,2])[0,1],np.corrcoef(X[:,1],X[:,2])[0,1],np.corrcoef(X[:,0],X[:,1])[0,1]),'sd',X.std(0).round(2))
P=[(C[(f,i,'A')]['d'].get(2),C[(f,i,'B')]['d'].get(2),f) for (f,i,c) in C if c=='A' and (f,i,'B') in C]
m={f:np.mean([[a,b] for a,b,g in P if g==f],0) for f in F}; Q=np.array([[a-m[f][0],b-m[f][1]] for a,b,f in P]); print('same start, A2-B2 corr %.2f'%np.corrcoef(Q.T)[0,1],'mean B2-A2 %.2f'%np.mean([b-a for a,b,_ in P]))
