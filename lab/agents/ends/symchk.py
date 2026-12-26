import json,sys,numpy as np,glob
from collections import Counter
H=1500-0.02
for f in sorted(glob.glob('run/b_*_5.json')):
    B=json.load(open(f)); out=[]
    for b in B[:4]:
        w=b['w']; P=[tuple(p) for p in b['pls']]
        # centre 2cx: vote over pairs of same type
        best=None
        cand=[]
        for i,r,x,y in P:
            for j,s,u,v in P:
                if i==j and abs((r+np.pi-s+np.pi)%(2*np.pi)-np.pi)<0.15 and abs(H-y-v)<30: cand.append((x+u)%w)
        for c in cand:
            dist=[]
            for i,r,x,y in P:
                d=1e9
                for j,s,u,v in P:
                    if i!=j: continue
                    dx=abs((c-x-u+w/2)%w-w/2); dy=abs(H-y-v); dr=abs((r+np.pi-s+np.pi)%(2*np.pi)-np.pi)
                    d=min(d,dx+dy+dr*150)
                dist.append(d)
            m=sorted(dist)[int(len(dist)*.8)]
            if best is None or m<best[0]: best=(m,np.median(dist),max(dist),sum(d<8 for d in dist),len(dist))
        out.append(None if best is None else tuple(round(float(t),1) for t in best))
    print(f[6:12],[(b['k'],round(b['w'],1)) for b in B[:4]],out)
