# How alike are the garments of different organiser files? Per piece: area, long and short side of the min-area box, perimeter.
import json,glob,sys,os,numpy as np
from collections import Counter
from scipy.optimize import linear_sum_assignment
from scipy.spatial import ConvexHull
def polys(o):
    if isinstance(o,dict):
        for v in o.values(): yield from polys(v)
    elif isinstance(o,list):
        if len(o)>2 and isinstance(o[0],list) and len(o[0])==2 and isinstance(o[0][0],(int,float)): yield o
        else:
            for v in o: yield from polys(v)
def desc(p):
    p=np.array(p,float); q=np.roll(p,-1,0); A=abs((p[:,0]*q[:,1]-q[:,0]*p[:,1]).sum())/2; h=p[ConvexHull(p).vertices]; e=np.roll(h,-1,0)-h; best=None
    for a in np.arctan2(e[:,1],e[:,0]):
        c,s=np.cos(a),np.sin(a); r=h@np.array([[c,-s],[s,c]]); w=np.ptp(r,0); k=w[0]*w[1]
        if best is None or k<best[0]: best=(k,max(w),min(w))
    return [np.sqrt(A),best[1],best[2],np.hypot(*(q-p).T).sum()/4]
F=sorted(glob.glob(sys.argv[1]+'/*.json')); X=[]; T=[]
for f in F:
    d=json.load(open(f)); P=list(polys(d)); X.append(np.array([desc(p) for p in P])); T.append(len(P))
print(len(F),'files; polygons per file',Counter(T).most_common(6))
S=[tuple(sorted(tuple(np.round(r,0)) for r in x)) for x in X]; print('identical garments (1 mm):',len(S)-len(set(S)))
allp=Counter(r for s in S for r in s); print('distinct pieces',len(allp),'of',sum(allp.values()),'; shared by >1:',sum(v for v in allp.values() if v>1))
rng=np.random.default_rng(1); q=[i for i,f in enumerate(F) if os.path.basename(f)[4:10] in open('bench/files20.txt').read().split()]
tot=np.array([np.sort(x[:,0])[::-1].sum() for x in X]); out=[]
for i in q:
    b=[]
    for j in range(len(F)):
        if j==i or len(X[j])!=len(X[i]): continue
        C=np.abs(X[i][:,None]-X[j][None]).mean(2); r,c=linear_sum_assignment(C); b.append((C[r,c].sum()/X[i].mean(1).sum(),j))
    b.sort(); out.append(b[0][0]); print(os.path.basename(F[i])[4:10],'nearest',[(os.path.basename(F[j])[4:10],round(100*v,1)) for v,j in b[:3]],'median',round(100*np.median([v for v,_ in b]),1))
print('median nearest size difference %',round(100*np.median(out),1))
