import json,glob,random,collections,re
T={4,10,20,30,40,50,60,70}
d=collections.defaultdict(dict); err=[]
for p in sorted(glob.glob('kaggle/results/perinest-shard-*/results_*.jsonl')):
    for l in open(p,encoding='utf-8'):
        r=json.loads(l)
        if 'error' in r: err.append((r['file'],r['mode'],r['error'][:150]))
        d[int(r['file'][4:10])][r['mode']]=r
allr=[r for v in d.values() for r in v.values()]
ok=lambda r:r.get('check',{}).get('valid') is True and r['wall']<=120
print('files',len(d),'runs',len(allr),'errors',len(err),err[:5]); print('valid',sum(ok(r) for r in allr),'max wall',max(r['wall'] for r in allr))
for r in allr:
    if not ok(r): print('BAD',r['file'],r['mode'],r['wall'],str(r.get('check'))[:200])
AREA=6000*1500
def rep(F,t):
    W=[d[i]['warm'] for i in F]; P=[d[i]['periodic'] for i in F]
    n=lambda r:r['check']['n'] if ok(r) else 0; wa=lambda r:r['check']['WA'] if ok(r) else AREA
    D=[n(p)-n(w) for p,w in zip(P,W)]; a,b=sum(map(wa,W)),sum(map(wa,P))
    print(f'== {t}: files {len(F)} | sets warm {sum(map(n,W))} per {sum(map(n,P))} | WA m2 {a/1e6:.1f} -> {b/1e6:.1f} ({100*(b/a-1):.1f}%) | util {100*(1-a/AREA/len(F)):.2f} -> {100*(1-b/AREA/len(F)):.2f} | W/T/L {sum(x>0 for x in D)}/{sum(x==0 for x in D)}/{sum(x<0 for x in D)} | diff {sorted(collections.Counter(D).items())}')
    return F,[wa(w) for w in W],[wa(p) for p in P]
full=[i for i in sorted(d) if len(d[i])==2]
rep(full,'all'); F,a,b=rep([i for i in full if i not in T],'without 8 tuning files')
s20={int(x) for x in open('bench/files20.txt').read().split()}; rep([i for i in F if i not in s20],'also without the 20 local files')
random.seed(0); B=[]
for _ in range(5000):
    k=random.choices(range(len(F)),k=len(F)); B.append(100*(sum(b[j] for j in k)/sum(a[j] for j in k)-1))
B.sort(); print('95%% CI of waste change %.1f..%.1f'%(B[125],B[4874]))
q=sorted(F,key=lambda i:d[i]['warm']['check']['n'])
for k in range(4): G=q[len(q)*k//4:len(q)*(k+1)//4]; rep(G,f"n(warm) {d[G[0]]['warm']['check']['n']}-{d[G[-1]]['warm']['check']['n']}")
L=sorted((d[i]['periodic']['check']['n']-d[i]['warm']['check']['n'],i) for i in F); print('worst',L[:12],'best',L[-6:])
for x,i in L[:4]: print(i,d[i]['warm']['check']['n'],d[i]['periodic']['check']['n'],d[i]['periodic']['log'][:400])
# how far a result is from the bound / needing the whole-sheet step
print('global step decided', sum(bool(re.search(r'global n=\d+ ok|global.*success',d[i]['periodic'].get('log',''))) for i in F))
