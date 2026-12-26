# python an_design.py ROUND.. : effect of each setting (low to high) and of each pair, from the runs of bench_ideas44.py; file and machine are taken out
import json,glob,sys,itertools,re,numpy as np
N=['QUICK','CAP','HOPAT .15','HOPM 1.5','ENDS late','TIRED 4','HTEMP .005','SIZE .2','BIGMV .35','KICK']
R=[json.loads(l) for r in sys.argv[1:] for p in glob.glob(f'kaggle/real/results/spade-ideas-r{r}-*/*.jsonl') for l in open(p)]
bad=[r for r in R if 'util' not in r or not r.get('valid')]; R=[r for r in R if r not in bad]; print(len(R),'runs, invalid or failed',len(bad),[b.get('error','invalid') for b in bad][:3])
X=np.array([r['x'] for r in R],float); f=[r['file'] for r in R]; c=[(r['cpu'],r['shard']) for r in R]
dum=lambda v:np.array([[x==u for u in sorted(set(v))[1:]] for x in v],float).reshape(len(v),-1)
base=np.hstack([np.ones((len(R),1)),dum(f),dum(c)]); P=list(itertools.combinations(range(10),2)); XP=np.array([X[:,i]*X[:,j] for i,j in P]).T
def fit(M,y):
    A=np.hstack([M,base]); b,_,rk,_=np.linalg.lstsq(A,y,rcond=None); e=y-A@b; s2=e@e/(len(y)-rk); return b,np.sqrt(s2*np.diag(np.linalg.pinv(A.T@A))),s2**.5
Y=dict(block=np.array([100*r['dens'][0][1] for r in R]),score=np.array([100*r['util'] for r in R]))
for n,y in Y.items():
    b,s,sd=fit(X,y); print(f'\n{n}: mean {y.mean():.2f}, spread between equal runs {sd:.2f}')
    for i in np.argsort(-b[:10]): print(f'  {N[i]:11} {2*b[i]:+.3f} +- {2*s[i]:.3f}')
    if len(R)>250:
        b,s,_=fit(np.hstack([X,XP]),y); o=sorted(range(45),key=lambda q:-abs(b[10+q]/s[10+q]))[:8]; print('  strongest pairs (45 tested, 2 beyond two errors expected by chance):',', '.join(f'{N[P[q][0]]} x {N[P[q][1]]} {2*b[10+q]:+.2f} +- {2*s[10+q]:.2f}' for q in o))
