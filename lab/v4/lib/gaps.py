# free room between the large pieces of solved blocks: how much of it is too narrow for any small piece, how full is the rest
import json,glob,sys,numpy as np; sys.path.insert(0,'s3'); import again,tmpl
D='../../../data/extracted/ITHackathon-main/train/'; H=again.H; S={}
for fn in glob.glob('../../../kaggle/real/results/spade-ideas-r32-*/library_*.jsonl'):
    for l in open(fn): r=json.loads(l); S.setdefault(r['file'],r['blocks'])
ys=np.arange(2.,H,4.); out=[]
for f in sorted(S)[::3]:
    I=json.load(open(D+f'set_{f}.json')); G=tmpl.load(D+f'set_{f}.json'); am=max(p['area'] for p in G['P']); T=[i for i,p in enumerate(G['P']) if p['area']>=.12*am]; sm=[p for i,p in enumerate(G['P']) if i not in T]
    if not sm: continue
    g=min(p['box'][1] for p in sm)+2; As=sum(p['area']*p['q'] for p in sm); C={i:np.array(I['pieces'][i]['vertices'],float)-G['P'][i]['c'] for i in T}
    for b in S[f]:
        w,k=b['w'],b['k']; F=[p for p in b['pls'] if p[0] in C]; full=len(F)==k*sum(G['P'][i]['q'] for i in T); E=[(i,t,x,y) for i,t,x,y in F]+([] if full else [(i,t+np.pi,w-x,H-y) for i,t,x,y in F]); iv=[[] for _ in ys]
        for i,t,x,y in E:
            l,r=again.sides(C[i]@again.rot(t)+[x,y],ys)
            for z in np.where(np.isfinite(l))[0]: iv[z].append((l[z]%w,r[z]-l[z]))
        nar=use=0
        for v in iv:
            if not v: use+=w; continue
            v.sort(); 
            for a,(q,d) in enumerate(v): n=v[(a+1)%len(v)][0]+(w if a==len(v)-1 else 0)-q-d; n=max(n,0); nar+=n*(n<g); use+=n*(n>=g)
        out.append((f,k,100*k*G['area']/w/1500,g,As*k/w/H*100,nar*4/w/H*100,use*4/w/H*100))
A=np.array([o[1:] for o in out]); fill=A[:,3]/A[:,5]; print(len(A),'blocks; density %.1f | small pieces %.1f %% of the block | narrow gaps %.1f %% | usable gaps %.1f %% | small / usable: median %.2f, quartiles %s'%(A[:,1].mean(),A[:,3].mean(),A[:,4].mean(),A[:,5].mean(),np.median(fill),np.percentile(fill,[10,25,75,90]).round(2)))
q=np.argsort(A[:,3]); 
for z in np.array_split(q,4): print('small share %.1f: narrow %.1f usable %.1f fill %.2f density %.1f'%tuple([A[z,3].mean(),A[z,4].mean(),A[z,5].mean(),np.median(fill[z]),A[z,1].mean()]))
d=[(a[4]-b[4],a[1]-b[1]) for a,b,fa,fb in ((A[i],A[j],out[i][0],out[j][0]) for i in range(len(A)) for j in range(i)) if fa==fb]; d=np.array(d); print('within a file: corr(narrow gaps, density) %.2f over %d pairs'%(np.corrcoef(d.T)[0,1],len(d)))
