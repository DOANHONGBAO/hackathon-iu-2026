# for every file: density the rest of the pieces must reach for n+1 sets when the strips lie end to end in full rows, against the density needed now
import json,sys,itertools,numpy as np
from shapely.geometry import Polygon
def box(v):
    g=Polygon(v); c=list(g.minimum_rotated_rectangle.exterior.coords); a=np.hypot(c[0][0]-c[1][0],c[0][1]-c[1][1]); b=np.hypot(c[1][0]-c[2][0],c[1][1]-c[2][1]); return g.area,max(a,b),min(a,b)
def load(f):
    I=json.load(open(f'data/extracted/ITHackathon-main/train/set_{f}.json')); T=[]; A=0
    for i,q in enumerate(I['pieces']):
        if 'vertices' not in q: A+=np.pi*q['radius']**2*q['quantity']; continue
        a,l,w=box(q['vertices']); A+=a*q['quantity']
        if a/(l*w)>.93 and l>100: T.append((i,l,w,q['quantity'],a))
    return I,A,T
def rows(items,L):
    """items (length, height, id): first fit, highest rows first; returns rows as lists"""
    R=[]
    for it in sorted(items,key=lambda x:(-x[1],-x[0])):
        for r in R:
            if r['used']+it[0]+1.01<=L-.02+1.01: r['used']+=it[0]+1.01; r['it'].append(it); break
        else: R.append(dict(used=it[0]+1.01,h=it[1],it=[it]))
    return R
def plan(f,n):
    I,A,T=load(f); L,W=I['L'],I['W']; best=(n*A/(L*W),None)
    for m in range(1,2**len(T)):
        S=[t for j,t in enumerate(T) if m>>j&1]; it=[(t[1],t[2],t[0]) for t in S for _ in range(n*t[3])]; R=rows(it,L)
        for drop in (0,1,2): # the last (emptiest) rows are left out: their strips go into the free room of the main part
            K=sorted(R,key=lambda r:-r['used'])[:len(R)-drop]
            if not K or drop and sum(len(r['it']) for r in R)-sum(len(r['it']) for r in K)>2: continue
            W1=W-sum(r['h']+1.01 for r in K); a=n*(A-sum(t[4]*t[3] for t in S))+sum(next(t[4] for t in S if t[0]==x[2]) for r in R if r not in K for x in r['it'])
            d=a/(L*W1)
            if d<best[0]-1e-6: best=(d,[t[0] for t in S],len(K),round(W1,1),sum(len(r['it']) for r in R)-sum(len(r['it']) for r in K))
    return n*A/(L*W),best
if __name__=='__main__':
    import glob,re,collections as C
    N=C.defaultdict(lambda:[0,0])
    for p in glob.glob('kaggle/real/results/spade-ideas-r12-*/*.jsonl'):
        for l in open(p,encoding='utf-8'):
            d=json.loads(l); k=max(float(x) for x in re.findall(r'k\d+ ([\d.]+)%',d['log'])); q=N[d['file'][4:10]]; q[0]=max(q[0],d['n']); q[1]=max(q[1],k)
    g=[]
    for f,(n,k) in sorted(N.items()):
        now,b=plan(f,n+1); g.append(now-b[0]); print(f,'best n',n,'block %.2f'%k,'| n+1 needs now %.2f, rest needs %.2f, easier by %.2f'%(100*now,100*b[0],100*(now-b[0])),b[1:])
    print('mean %.2f, files easier by >0.5: %d, >1: %d'%(100*np.mean(g),sum(x>.005 for x in g),sum(x>.01 for x in g)))
