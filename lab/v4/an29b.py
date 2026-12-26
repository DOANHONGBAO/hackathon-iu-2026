import json,glob,collections as C,statistics as S
W={}; mach=C.Counter()
for p in glob.glob('kaggle/real/results/spade-ideas-r29-*/results_*.jsonl'):
    for l in open(p):
        r=json.loads(l); W[r['file'][4:10],r['type'],r['sign'],r['seed']]=(min(w/k for k,w in r['blocks']),r['area'])
den=lambda *v: sum(a for _,a in v)/sum(w for w,_ in v)/15
def corr(x,y):
    a,b=S.mean(x),S.mean(y); return sum((u-a)*(v-b) for u,v in zip(x,y))/(sum((u-a)**2 for u in x)*sum((v-b)**2 for v in y))**.5
for nm,f in (('mean of more and fewer',lambda F,t,s:den(W[F,t,1,s],W[F,t,-1,s])),('more only',lambda F,t,s:den(W[F,t,1,s])),('fewer only',lambda F,t,s:den(W[F,t,-1,s]))):
    X=[];Y=[];fx=[]
    for F in sorted({k[0] for k in W}):
        ty=sorted({k[1] for k in W if k[0]==F and k[1]>=0}); a=[f(F,t,1) for t in ty]; b=[f(F,t,2) for t in ty]; X+=[v-S.mean(a) for v in a]; Y+=[v-S.mean(b) for v in b]; fx.append((S.mean(a),S.mean(b)))
    d=[x-y for x,y in zip(X,Y)]; print('%-24s within-file correlation between seeds %.2f (n %d) | sd of one value %.2f, noise sd %.2f, real sd %.2f'%(nm,corr(X,Y),len(X),S.pstdev(X+Y),S.pstdev(d)/2**.5,max(0,S.pstdev(X+Y)**2-S.pstdev(d)**2/2)**.5))
