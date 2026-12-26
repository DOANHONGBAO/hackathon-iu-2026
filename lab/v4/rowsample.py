import sys,random,numpy as np; sys.path.insert(0,'work/v4')
from rowplan import *
random.seed(5); g=[]
for i in random.sample(range(1000),120):
    f='%06d'%i; I,A,T=load(f)
    if sum(t[4]*t[3] for t in T)<.02*A: g.append(0); continue
    T.sort(key=lambda t:-t[4]*t[3]); n=int(.885*I['L']*I['W']/A)+1; now,b=plan(f,n); g.append(100*(now-b[0]))
    if g[-1]>.5: print(f,'n',n,'%.2f -> %.2f'%(100*now,100*b[0]),b[1:],flush=True)
print(len(g),'files, mean %.2f'%np.mean(g),'>0.3: %d >0.5: %d >1: %d'%tuple(sum(x>t for x in g) for t in(.3,.5,1)))
