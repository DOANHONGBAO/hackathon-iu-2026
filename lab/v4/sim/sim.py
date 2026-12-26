# how alike are the garments of different files? turning-invariant outline distance between pieces, then the best one-to-one match between files
import json,glob,numpy as np,sys
from scipy.optimize import linear_sum_assignment as lsa
N=64
def outline(v):
    v=np.array(v,float); d=np.r_[v,v[:1]]; s=np.r_[0,np.cumsum(np.hypot(*np.diff(d,axis=0).T))]
    t=np.linspace(0,s[-1],N,endpoint=False); p=np.c_[np.interp(t,s,d[:,0]),np.interp(t,s,d[:,1])]
    x,y=v.T; X,Y=np.roll(x,-1),np.roll(y,-1); a=.5*np.sum(x*Y-X*y)
    if a<0: p=p[::-1]; a=-a
    z=(p[:,0]+1j*p[:,1]); return z-z.mean(),a
F=[];Z=[];A=[];Q=[];own=[]
for i,f in enumerate(sorted(glob.glob('data/extracted/ITHackathon-main/train/*.json'))):
    F.append(f[-11:-5])
    for p in json.load(open(f))['pieces']:
        z,a=outline(p['vertices']); Z.append(z);A.append(a);Q.append(p['quantity']);own.append(i)
Z=np.array(Z);A=np.array(A);Q=np.array(Q);own=np.array(own); print(len(Z),'pieces')
H=np.fft.fft(Z,axis=1); E=(abs(Z)**2).sum(1)
# rms outline gap (mm) over all rotations and start points
def dist(i):
    c=np.fft.ifft(np.conj(H[i])*H,axis=1); m=abs(c).max(1); return np.sqrt(np.maximum(E[i]+E-2*m,0)/N)
idx=[np.flatnonzero(own==i) for i in range(len(F))]; tot=np.array([np.sum(A[j]*Q[j]) for j in idx])
test=[int(a) for a in range(0,len(F),10)] if len(sys.argv)<2 else [F.index(x) for x in sys.argv[1:]]
R=[]
for t in test:
    D=np.array([dist(i) for i in idx[t]]); best=[]
    for o in range(len(F)):
        if o==t or len(idx[o])!=len(idx[t]) or sorted(Q[idx[o]])!=sorted(Q[idx[t]]): continue
        C=D[:,idx[o]]+1e3*(Q[idx[t]][:,None]!=Q[idx[o]][None]); r,c=lsa(C*(A[idx[t]]*Q[idx[t]])[:,None]); w=A[idx[t]]*Q[idx[t]]
        best.append(((C[r,c]*w).sum()/w.sum(),C[r,c].max(),F[o],tot[o]/tot[t]))
    best.sort(); R.append((best[0] if best else (999,999,'-',0),len(best)))
    if len(sys.argv)>1 or t%100==0: print(F[t],len(idx[t]),'types; files of the same make-up',len(best),'| nearest:',' '.join('%s %.1f mm (worst %.0f, size %.2f)'%(b[2],b[0],b[1],b[3]) for b in best[:3]))
g=np.array([r[0][0] for r in R]); print('nearest file, weighted outline gap mm: quantiles 5/25/50/75',np.percentile(g,[5,25,50,75]).round(1),'| share under 2/5/10/20 mm',[(g<x).mean().round(2) for x in (2,5,10,20)])
