import sys,numpy as np; sys.path.insert(0,'work/v4')
from rowplan import *
from concurrent.futures import ProcessPoolExecutor
def one(i):
    f='%06d'%i; I,A,T=load(f)
    if sum(t[4]*t[3] for t in T)<.02*A: return None
    r=[]; e=.885*I['L']*I['W']/A
    if len(T)>5: return None
    for n in (int(e),int(e)+1):
        now,b=plan(f,n)
        if b[1]: r.append((round(100*(now-b[0]),2),f,n,round(100*now,2),round(100*b[0],2),b[1],b[2],b[4]))
    return max(r) if r else None
if __name__=='__main__':
    with ProcessPoolExecutor(4) as x: R=[r for r in x.map(one,range(1000),chunksize=10) if r]
    R.sort(reverse=True); print(len(R),'files with a plan; >0.3: %d >0.5: %d >1: %d'%tuple(sum(r[0]>t for r in R) for t in(.3,.5,1)))
    for r in R[:60]: print(*r)
