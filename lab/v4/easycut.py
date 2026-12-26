# does a block that can be cut with little loss reach the extra set more often? best straight-outline cut of the best block of every finished 5-minute run
import json,glob,numpy as np,collections
D='data/extracted/ITHackathon-main/train/set_%s.json'; C={}
def inst(f):
    if f not in C:
        from shapely.geometry import Polygon
        P=json.load(open(D%f))['pieces']; S=[]
        for x in P: v=np.array(x['vertices'],float); c=Polygon(v).centroid; S.append(v-[c.x,c.y])
        C[f]=(S,[x['quantity'] for x in P])
    return C[f]
def cut(f,b,n):
    S,Q=inst(f); W=b['w']; E=[]
    for q in b['pls']:
        t,(r,x,y)=q[0],(q[1:] if len(q)==4 else (q[1][0],*q[1][1])); h=S[t][:,0]*np.cos(r)-S[t][:,1]*np.sin(r)+x; E.append((t,h.min(),h.max()))
    best=1e9
    for x0 in {e[1]%W for e in E}:
        v=collections.defaultdict(list)
        for t,a,z in E: s=x0-1e-3+(a-x0+1e-3)%W+z-a; v[t]+=[s+j*W for j in range(n//b['k']+3)]
        best=min(best,max(sorted(v[t])[q*n-1] for t,q in enumerate(Q) if q)-x0)
    return best+1.0
R=[]
for p in glob.glob('kaggle/real/results/spade-ideas-r3[678]-*/*.jsonl')+['work/v4/thr_hop.jsonl','work/v4/thr_late.jsonl','work/v4/thr_skel.jsonl']:
    for l in open(p):
        r=json.loads(l)
        if r.get('best') and r.get('n') and (r.get('time') or 292)>250: R.append((r['file'][-11:-5] if r['file'].endswith('.json') else r['file'],r['n'],r['best'][0]))
X=[]
for f,n,b in R:
    per=b['w']/b['k']; m=int(6000/per) # sets the density allows
    if m not in (n,n+1): continue
    c=cut(f,b,m); X.append((f,1-m*per/6000,c-m*per,c-6000,int(n==m)))
print(len(X),'runs of',len(R)); a=np.array([x[1:] for x in X]); np.save('work/v4/easycut.npy',a)
print('cut loss mm: median %.0f, 10%% %.0f, 90%% %.0f'%tuple(np.percentile(a[:,1],[50,10,90])))
for lo,hi in ((0,.002),(.002,.0035),(.0035,.005),(.005,.007)):
    s=a[(a[:,0]>=lo)&(a[:,0]<hi)]
    if len(s)<6: print(lo,hi,len(s)); continue
    g=s[:,1]<=np.median(s[:,1]); print(f'spare {lo*100:.2f}..{hi*100:.2f}%: {len(s)} runs, won {s[:,3].mean():.0%}; easy half {s[g,3].mean():.0%} (loss {s[g,1].mean():.0f} mm), hard half {s[~g,3].mean():.0%} ({s[~g,1].mean():.0f} mm)')
s=a[a[:,0]<.007]; x=np.c_[np.ones(len(s)),(s[:,0]-s[:,0].mean())/s[:,0].std(),(s[:,1]-s[:,1].mean())/s[:,1].std()]; w=np.zeros(3)
for _ in range(50): p=1/(1+np.exp(-x@w)); H=x.T@(x*(p*(1-p))[:,None])+1e-6*np.eye(3); w+=np.linalg.solve(H,x.T@(s[:,3]-p))
print('logistic, per standard deviation: spare %.2f +- %.2f, cut loss %.2f +- %.2f'%(w[1],np.linalg.inv(H)[1,1]**.5,w[2],np.linalg.inv(H)[2,2]**.5),'files',len({x[0] for x in X if x[1]<.007}))
