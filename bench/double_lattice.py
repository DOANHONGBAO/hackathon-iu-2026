# densest layout of ONE piece type alternating 0/180 (double lattice, 1 mm gap, endless fabric) against the density of the mixed block found by the solver
import json,sys,time,numpy as np,shapely as sh
from shapely.geometry import Polygon,MultiPolygon
from shapely.ops import unary_union
from concurrent.futures import ProcessPoolExecutor
ROOT='data/extracted/ITHackathon-main/train/'; C=3.0
def mink(A,B):
    a=np.asarray(A.exterior.coords)[:-1]; b=np.asarray(B.exterior.coords)[:-1]
    a2=np.roll(a,-1,0); b2=np.roll(b,-1,0); i,j=np.meshgrid(range(len(a)),range(len(b)),indexing='ij'); i=i.ravel(); j=j.ravel()
    q=np.stack([a[i]+b[j],a2[i]+b[j],a2[i]+b2[j],a[i]+b2[j],a[i]+b[j]],1); P=sh.polygons(q); P=P[sh.area(P)>1e-6]
    ex=[sh.affinity.translate(A,*b[0]),sh.affinity.translate(B,*a[0])]
    u=unary_union(list(sh.make_valid(P))+ex).buffer(1.0,quad_segs=2)
    if isinstance(u,MultiPolygon): u=max(u.geoms,key=lambda g:g.area)
    return Polygon(u.exterior)
class Look:
    def __init__(s,p):
        x0,y0,x1,y1=p.bounds; C=s.c=min(3.0,max(x1-x0,y1-y0)/500); s.o=np.array([x0,y0]); s.n=(int((x1-x0)/C)+2,int((y1-y0)/C)+2)
        X,Y=np.meshgrid(x0+C*np.arange(s.n[0]),y0+C*np.arange(s.n[1]),indexing='ij'); sh.prepare(p); s.m=sh.contains_xy(p,X,Y)
        e=p.buffer(max(1.5*s.c,1.5)).exterior; s.b=np.array([e.interpolate(d).coords[0] for d in np.arange(0,e.length,e.length/110)])
    def __call__(s,q):
        k=np.rint((q-s.o)/s.c).astype(int); ok=(k[...,0]>=0)&(k[...,1]>=0)&(k[...,0]<s.n[0])&(k[...,1]<s.n[1]); r=np.zeros(ok.shape,bool); r[ok]=s.m[k[...,0][ok],k[...,1][ok]]; return r
CO=sorted([(a,b) for a in range(0,9) for b in range(-8,9) if a>0 or b>0],key=lambda c:c[0]**2+c[1]**2)
def hit(p,q): return sh.intersects(p,q) and sh.area(sh.intersection(p,q))>1e-3*p.area
def exact(p,m,x):
    # smallest widening at which real polygons are 1 mm apart (0.1 mm slack), all copies near the first one
    sh.prepare(p)
    for k in range(26):
        f=1+.002*k; t,u,v=x[:2]*f,x[2:4]*f,x[4:]*f; ok=True
        for a in range(-9,10):
            for b in range(-9,10):
                l=a*u+b*v
                if (a or b) and hit(p,sh.affinity.translate(p,*l)) or hit(p,sh.affinity.translate(m,*(t+l))): ok=False; break
            if not ok: break
        if ok: return f*f
    return None
def bad(N0,N1,t,u,v):
    r=N1(t); w=np.where(~r)[0]
    for a,b in CO:
        if not len(w): break
        l=a*u[w]+b*v[w]; x=N0(l)|N1(t[w]+l)|N1(t[w]-l); r[w[x]]=True; w=w[~x]
    return r
def reduce(x):
    t,u,v=x[:2].copy(),x[2:4].copy(),x[4:].copy()
    for _ in range(50):
        if u@u>v@v: u,v=v,u
        k=round(float(u@v)/float(u@u))
        if k==0: break
        v=v-k*u
    return np.concatenate([t,u,v])
def red(y): uv=np.abs((y[:,2:4]*y[:,4:]).sum(1)); return uv<=.62*np.minimum((y[:,2:4]**2).sum(1),(y[:,4:]**2).sum(1))
def one(a):
    f,vs,q=a; p0=Polygon(vs).buffer(0); p=p0.simplify(1.0); 
    if isinstance(p,MultiPolygon): p=max(p.geoms,key=lambda g:g.area)
    A=Polygon(vs).area; m=sh.affinity.scale(p,-1,-1,origin=(0,0)); N0,N1=Look(mink(p,m)),Look(mink(p,p)); rng=np.random.default_rng(1); best=[]
    for t in N1.b[::3]:
        B=np.concatenate([N0.b,N1.b-t,t-N1.b]); B=B[(B[:,1]>0)&~(N0(B)|N1(t+B)|N1(t-B))]
        if len(B)<2: continue
        if len(B)>110: B=B[rng.choice(len(B),110,False)]
        u=B[:,None]; v=B[None]; d=np.abs(u[...,0]*v[...,1]-u[...,1]*v[...,0]); d=np.where(d<2*A,np.inf,d); O=np.argsort(d,axis=None); O=O[:np.isfinite(d).sum()]
        for c in range(0,len(O),1500):
            o=O[c:c+1500]; i,j=np.unravel_index(o,d.shape)
            ok=~bad(N0,N1,np.repeat(t[None],len(o),0),B[i],B[j])
            if ok.any(): k=np.argmax(ok); best.append((d[i[k],j[k]],np.concatenate([t,B[i[k]],B[j[k]]]))); break
    best.sort(key=lambda x:x[0]); out=np.inf
    for d,x in best[:6]:
        x=reduce(x); s=.05*A**.5
        for r in range(45):
            y=x+rng.normal(size=(500,6))*s*(rng.random((500,6))<.6); e=np.abs(y[:,2]*y[:,5]-y[:,3]*y[:,4]); w=np.where((e<d)&(e>2*A)&red(y))[0]
            if len(w): w=w[~bad(N0,N1,y[w,:2],y[w,2:4],y[w,4:])]
            if len(w): k=w[np.argmin(e[w])]; d,x=e[k],y[k]
            else: s*=.8
        e=exact(p0,sh.affinity.scale(p0,-1,-1,origin=(0,0)),x)
        if e: out=min(out,d*e)
    return f,A*q,2*A/out if np.isfinite(out) else None,A
if __name__=='__main__':
    T0=time.time(); R=[json.loads(l) for l in open('bench/v4/grd1.jsonl',encoding='utf-8')]; base={r['file']:r['best'] for r in R if r['variant']=='spade-180'}
    J=[]; F=sorted(base)[::6]
    for f in F:
        for p in json.load(open(ROOT+f,encoding='utf-8'))['pieces']: J.append((f,p['vertices'],int(p['quantity'])))
    # check on a shape with a known answer: every triangle tiles the plane with its 180 degree copy
    for n,v in (('square',[[0,0],[300,0],[300,300],[0,300]]),('L',[[0,0],[400,0],[400,150],[150,150],[150,400],[0,400]])): z=one((n,v,1)); print(n,z)
    print('triangle (100 %% without the gap): %.1f %%'%(100*(one(('t',[[0,0],[500,0],[130,400]],1))[2] or 0)))
    with ProcessPoolExecutor(4) as ex: Z=list(ex.map(one,J,chunksize=2))
    print('types',len(Z),'no result',sum(z[2] is None for z in Z)); D=[]
    for f in F:
        z=[x[:2]+(x[2] or base[f]/100,x[3]) for x in Z if x[0]==f]; a=sum(x[1] for x in z); h=100*a/sum(x[1]/x[2] for x in z); D.append(h-base[f])
        print(f[-11:-5],'one type per region %.1f  mixed block %.1f  diff %+.1f'%(h,base[f],D[-1]),' types '+' '.join('%.0f'%(100*x[2]) for x in sorted(z,key=lambda x:-x[1])))
    print('mean diff %+.2f, better in %d of %d files; %.0f s'%(np.mean(D),sum(d>0 for d in D),len(D),time.time()-T0))
