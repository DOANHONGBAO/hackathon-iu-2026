# smallest period of the larger pieces alone (heights and turns as in the block, neighbours keep their side), exact on lines 4 mm apart
import json,glob,sys,numpy as np,tmpl
from scipy.optimize import linprog
from scipy.sparse import coo_matrix
from multiprocessing import Pool
D='../../../data/extracted/ITHackathon-main/train/'; H=1501.98; ST=4.; YS=np.arange(ST/2,H,ST); GAP=1.
def rows(I,G,Q):
    n=len(Q); L=np.full((n,len(YS)),np.inf); X=np.full((n,len(YS)),-np.inf)
    for q,(i,t,x,y) in enumerate(Q):
        c=(np.array(I['pieces'][i]['vertices'],float)-G['P'][i]['c'])@np.array([[np.cos(t),np.sin(t)],[-np.sin(t),np.cos(t)]])+[0,y]; b=np.roll(c,-1,0)
        for (x1,y1),(x2,y2) in zip(c,b):
            if y1==y2: continue
            r=slice(*np.searchsorted(YS,[min(y1,y2),max(y1,y2)])); z=x1+(x2-x1)*(YS[r]-y1)/(y2-y1); L[q,r]=np.minimum(L[q,r],z); X[q,r]=np.maximum(X[q,r],z)
    return L,X
def period(I,G,b,thr):
    am=max(p['area'] for p in G['P']); Q=[q for q in map(tuple,b['pls']) if G['P'][q[0]]['area']>=thr*am]; n=len(Q); w=b['w']; L,X=rows(I,G,Q); d=np.array([(X[i]-L).max(1) for i in range(n)])+GAP; xs=np.array([q[2] for q in Q])
    i,j=np.where(np.isfinite(d)); dd=d[i,j]; k=np.ceil((dd-3-(xs[j]-xs[i]))/w); m=len(i); s=np.arange(m)
    A=coo_matrix((np.r_[np.ones(m),-np.ones(m),-k],(np.r_[s,s,s],np.r_[i,j,np.full(m,n)])),shape=(m,n+1)); r=linprog(np.r_[np.zeros(n),1],A_ub=A.tocsr(),b_ub=-dd,bounds=[(None,None)]*n+[(0,None)]); return r.fun if r.success else np.nan
def one(l):
    r=json.loads(l); I=json.load(open(D+f"set_{r['file']}.json")); G=tmpl.load(D+f"set_{r['file']}.json"); return r['file'],[(b['w']/b['k'],*[period(I,G,b,t)/b['k'] for t in (.0,.12,.35)]) for b in r['blocks']]
if __name__=='__main__':
    S={}
    for fn in glob.glob('../../../kaggle/real/results/spade-ideas-r32-*/library_*.jsonl'):
        for l in open(fn):
            if len(json.loads(l)['blocks'])>=3: S.setdefault(json.loads(l)['file'],l)
    with Pool(2) as P: R=P.map(one,list(S.values())[:int(sys.argv[1])])
    for q,t in ((1,'all pieces'),(2,'over 12 %'),(3,'over 35 %')):
        x=[];y=[];h=0;c=0;ra=[]
        for _,v in R:
            a=np.array(v); x+=list(np.log(a[:,q])-np.log(a[:,q]).mean()); y+=list(np.log(a[:,0])-np.log(a[:,0]).mean()); ra+=list(a[:,q]/a[:,0])
            for i in range(len(a)):
                for j in range(i): c+=1; h+=(a[i,q]<a[j,q])==(a[i,0]<a[j,0])
        print(t,': corr within a file %.2f, denser of two blocks picked %.0f %% of %d; period alone / block: 10/50/90 %% %s; spread %.1f %% / %.1f %%'%(np.corrcoef(x,y)[0,1],100*h/c,c,np.nanpercentile(ra,[10,50,90]).round(3),100*np.std(x),100*np.std(y)))
