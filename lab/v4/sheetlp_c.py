# Squeeze a complete sheet layout with every piece free to move (no periodic copies): how many mm shorter than the end stage left it?
import sys,json,time,os,numpy as np
sys.path.insert(0,'bench'); import compact as K
from shapely.geometry import Polygon
from shapely import affinity
import shapely
from scipy.optimize import linprog
from scipy.sparse import coo_matrix
E=900.
class Sheet(K.Blk):
    def __init__(s,f):
        d=json.load(open(f)); P=[Polygon(p['vertices']) for p in d['placements']]; s.W=1500.; s.free=True; s.k=1; s.sa=1
        s.c=np.array([p.centroid.coords[0] for p in P]); s.th=np.zeros(len(P)); s.base=[np.array(p.exterior.coords)[:-1]-c for p,c in zip(P,s.c)]
        s.par=[[q-c for q in K.parts(p)] for p,c in zip(P,s.c)]; s.r=np.array([np.linalg.norm(b,axis=1).max() for b in s.base]); s.w=max(p.bounds[2] for p in P); s.x0=min(p.bounds[0] for p in P)
    def near(s,reach):
        P=[Polygon(s.pos(i,b)) for i,b in enumerate(s.base)]; t=shapely.STRtree(P); a,b=t.query(P,predicate='dwithin',distance=reach); return P,[(i,j) for i,j in zip(a,b) if i<j]
    def viol(s):
        P,N=s.near(3.0); m=1e9
        for i,j in N:
            x=P[i].distance(P[j]); x=x if x>0 else -np.sqrt(P[i].intersection(P[j]).area); m=min(m,x)
        B=np.array([p.bounds for p in P]); return K.GAP-m,max(-B[:,1].min(),B[:,3].max()-s.W,s.x0-B[:,0].min(),B[:,2].max()-s.w,0)
    def step(s,tr,shrink=True):
        n=len(s.base); reach=4*tr+K.GAP+2; _,N=s.near(reach); Q=[[s.pos(i,q) for q in s.par[i]] for i in range(n)]; G=[[Polygon(q) for q in qs] for qs in Q]; R,C,V,b=[],[],[],[]; row=0; nphi=0; W0=3*n
        def add(co,rhs):
            nonlocal row
            for c,v in co: R.append(row); C.append(c); V.append(v)
            z=sum(v for c,v in co if c<3*n and c%3==0 and s.c[c//3,0]>E)   # control: the middle slides as one body
            if z: R.append(row); C.append(W0+1); V.append(z)
            b.append(rhs); row+=1
        for i,j in N:
            for A,gA in zip(Q[i],G[i]):
                for B,gB in zip(Q[j],G[j]):
                    if A[:,0].min()>B[:,0].max()+reach or B[:,0].min()>A[:,0].max()+reach or A[:,1].min()>B[:,1].max()+reach or B[:,1].min()>A[:,1].max()+reach: continue
                    pa,pb,d=K.closest(gA,gB)
                    if d>reach: continue
                    if d<1e-6: return None
                    nn=(pb-pa)/d; tt=np.array([-nn[1],nn[0]]); hA=A@nn; hB=B@nn; org=(pa+pb)/2; ph=3*n+2+nphi; f0=ph+1; nphi+=2
                    for a in A[hA>hA.max()-reach]:
                        ra=a-s.c[i]; add([(3*i,nn[0]),(3*i+1,nn[1]),(3*i+2,(nn@[-ra[1],ra[0]])/s.r[i]),(ph,(a-org)@tt/100),(f0,-1)],-K.GAP/2-(a-org)@nn)
                    for q in B[hB<hB.min()+reach]:
                        rb=q-s.c[j]; add([(3*j,-nn[0]),(3*j+1,-nn[1]),(3*j+2,-(nn@[-rb[1],rb[0]])/s.r[j]),(ph,-(q-org)@tt/100),(f0,1)],(q-org)@nn-K.GAP/2)
        for i in range(n):
            for v in s.pos(i,s.base[i]):
                rv=v-s.c[i]
                if v[1]<reach: add([(3*i+1,-1),(3*i+2,-rv[0]/s.r[i])],v[1])
                if v[1]>s.W-reach: add([(3*i+1,1),(3*i+2,rv[0]/s.r[i])],s.W-v[1])
                if v[0]<s.x0+reach: add([(3*i,-1),(3*i+2,rv[1]/s.r[i])],v[0]-s.x0)
                if v[0]>s.w-reach-4*tr: add([(3*i,1),(3*i+2,-rv[1]/s.r[i]),(W0,-1)],s.w-v[0])
        M=3*n+2+nphi; R+=list(range(row)); C+=[M]*row; V+=[-1.]*row; c=np.zeros(M+1); c[W0]=1; c[M]=1000
        bd=[((-tr,tr) if not E<=s.c[i,0]<=s.w-E else (0,0)) for i in range(n) for _ in range(3)]+[(-20*tr,0 if shrink else 4*tr),(-20*tr,20*tr)]+[(-10,10),(None,None)]*(nphi//2)+[(0,None)]
        r=linprog(c,A_ub=coo_matrix((V,(R,C)),shape=(row,M+1)).tocsr(),b_ub=b,bounds=bd,method='highs-ipm',options=dict(time_limit=150))
        if r.x is None: return None
        x=r.x[:3*n].reshape(n,3); return x[:,:2]+np.c_[(s.c[:,0]>E)*r.x[W0+1],np.zeros(n)],x[:,2]/s.r,r.x[W0],r.x[M],row
f=sys.argv[1]; T=float(sys.argv[2]); t0=time.time(); s=Sheet(f); w0=s.w; tr=float(sys.argv[3]) if len(sys.argv)>3 else 4.; print(os.path.basename(f),len(s.base),'pieces, length %.1f'%(w0-s.x0),'viol',[round(float(v),4) for v in s.viol()],flush=True)
while time.time()-t0<T and tr>.05:
    old=(s.c,s.th,s.w); m=s.step(tr)
    if m is None: tr/=2; print('no step',flush=True); continue
    s.app(m)
    for _ in range(3):
        v=max(s.viol())
        if v<1e-3: break
        q=s.step(max(2*v,.02),False)
        if q is None: break
        s.app(q)
    v=max(s.viol()); g=old[2]-s.w
    if v<1e-3 and g>1e-3:
        if g<.5*tr: tr/=2
    else: s.c,s.th,s.w=old; tr/=3
    print('%s %5.0fs tr %.2f shorter by %.2f mm viol %.4f'%(os.path.basename(f)[11:17],time.time()-t0,tr,w0-s.w,v),flush=True)
