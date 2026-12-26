# does the smallest period of the larger pieces alone (same heights, turns and order) tell which block of a file is denser?
import ctypes,json,glob,numpy as np,tmpl
D='../../../data/extracted/ITHackathon-main/train/'; H=1501.98; ST=12.; N=int(np.ceil(H/ST)); GAP=1.; f=ctypes.CDLL('./lap.dll').lap; f.restype=ctypes.c_float; P=lambda a:a.ctypes.data_as(ctypes.c_void_p)
def prof(w,y):
    """pieces with centroid at height y: first cell, leftmost and rightmost x per cell"""
    u=w; r0=int(max(0,(u[:,1].min()+y-GAP/2)//ST)); r1=int(min(N-1,(u[:,1].max()+y+GAP/2)//ST)); n=r1-r0+1; L=np.full(n,1e6); X=np.full(n,-1e6); a=u; b=np.roll(u,-1,0)
    lo=(r0+np.arange(n))*ST-y-GAP/2; hi=lo+ST+GAP
    for (x1,y1),(x2,y2) in zip(a,b):
        c=(hi>=min(y1,y2))&(lo<=max(y1,y2))
        if abs(y2-y1)<1e-9: e=np.array([[x1,x2]]*n)
        else: e=np.stack([x1+(x2-x1)*(np.clip(z,min(y1,y2),max(y1,y2))-y1)/(y2-y1) for z in (lo,hi)],1)
        L[c]=np.minimum(L[c],e[c].min(1)); X[c]=np.maximum(X[c],e[c].max(1))
    return r0,L-GAP/2,X+GAP/2
def period(I,G,b,thr,laps=8):
    am=max(p['area'] for p in G['P']); Q=[q for q in map(tuple,b['pls']) if G['P'][q[0]]['area']>=thr*am]; pr=[]
    for i,t,x,y in Q: c=(np.array(I['pieces'][i]['vertices'],float)-G['P'][i]['c'])@np.array([[np.cos(t),np.sin(t)],[-np.sin(t),np.cos(t)]]); pr.append(prof(c,y))
    n=len(Q); M=max(len(p[1]) for p in pr); L=np.zeros((n,M),np.float32); X=L.copy(); m=np.array([len(p[1]) for p in pr],np.int32); r=np.array([p[0] for p in pr],np.int32)
    for i,p in enumerate(pr): L[i,:m[i]]=p[1]; X[i,:m[i]]=p[2]
    o=np.argsort([q[2]%b['w'] for q in Q]).astype(np.int32); x=np.zeros(n,np.float32); return f(n,N,M,laps,P(m),P(r),P(L),P(X),P(o),P(x)),sum(G['P'][q[0]]['area'] for q in Q)
if __name__=='__main__':
    import sys; seen=set(); R=[]
    for fn in glob.glob('../../../kaggle/real/results/spade-ideas-r32-*/library_*.jsonl'):
        for l in open(fn):
            r=json.loads(l)
            if r['file'] in seen or len(r['blocks'])<3: continue
            seen.add(r['file']); I=json.load(open(D+f"set_{r['file']}.json")); G=tmpl.load(D+f"set_{r['file']}.json")
            R.append((r['file'],[(b['w']/b['k'],*[period(I,G,b,t)[0]/b['k'] for t in (.12,.35)],b['k']) for b in r['blocks']],[period(I,G,r['blocks'][0],t)[1]/r['blocks'][0]['k']/H for t in (.12,.35)]))
            if len(seen)>=int(sys.argv[1]): break
        if len(seen)>=int(sys.argv[1]): break
    for q,t in ((1,.12),(2,.35)):
        x=[];y=[];h=0;c=0;ra=[]
        for _,v,_ in R:
            a=np.array(v); x+=list(np.log(a[:,q])-np.log(a[:,q]).mean()); y+=list(np.log(a[:,0])-np.log(a[:,0]).mean()); ra.append(np.median(a[:,q]/a[:,0]))
            for i in range(len(a)):
                for j in range(i): c+=1; h+=(a[i,q]<a[j,q])==(a[i,0]<a[j,0])
        print('pieces over %d %%: corr within a file %.2f, denser one of two blocks picked %.0f %% of %d; large pieces alone need %.3f of the period; spread of both %.1f %% / %.1f %%'%(100*t,np.corrcoef(x,y)[0,1],100*h/c,c,np.median(ra),100*np.std(x),100*np.std(y)))
