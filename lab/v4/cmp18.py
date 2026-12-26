import json,glob,re,statistics as S,collections as C,sys
# compare version sys.argv[2] of round sys.argv[1] with the baselines base15 / base17, file by file
r,v=sys.argv[1:3]; D=C.defaultdict(dict)
for q in ('15','17','21',r):
    for p in glob.glob(f'kaggle/real/results/spade-ideas-r{q}-*/*.jsonl'):
        for l in open(p,encoding='utf-8'):
            d=json.loads(l)
            if 'log' in d and (d['version'] in ('base15','base17','base21') or q==r): D[d['file'][4:10],d['seed']]['base' if d['version'].startswith('base') else d['version']]=(d['n'],100*d['util'],max([float(x) for x in re.findall(r'k\d+ ([\d.]+)%',d['log'])] or [0]),d['check']['valid'],d['wall'])
high=set(open('kaggle/high18.txt').read().split())
for n,k in (('all',lambda f:True),('few sets',lambda f:f'set_{f}.json' not in high),('high',lambda f:f'set_{f}.json' in high)):
    P=[(x[v],x['base']) for (f,s),x in D.items() if v in x and 'base' in x and k(f)]
    if not P: continue
    ns=len({s for (f,s),x in D.items() if v in x and 'base' in x})
    print(n,len(P),'runs, valid',sum(a[3] for a,_ in P),'longest %.1f'%max(a[4] for a,_ in P),'sets per seed %.1f vs %.1f'%(sum(a[0] for a,_ in P)/ns,sum(b[0] for _,b in P)/ns))
    for i,m in ((1,'score'),(2,'block')):
        d=[a[i]-b[i] for a,b in P]; print('   ',m,'%.2f vs %.2f, diff %.2f +- %.2f, up %d down %d'%(S.mean(a[i] for a,_ in P),S.mean(b[i] for _,b in P),S.mean(d),S.stdev(d)/len(d)**.5,sum(x>1e-9 for x in d),sum(x<-1e-9 for x in d)))
print('changed sets',[(f,s,x['base'][0],x[v][0]) for (f,s),x in sorted(D.items()) if v in x and 'base' in x and x[v][0]!=x['base'][0]])

# pooled: the version's mean per file against the mean of all baseline seeds of that file
B=C.defaultdict(list); V=C.defaultdict(list)
for (f,s),x in D.items():
    if v in x: V[f].append(x[v])
for q in ('15','17','21'):
    for p in glob.glob(f'kaggle/real/results/spade-ideas-r{q}-*/*.jsonl'):
        for l in open(p,encoding='utf-8'):
            d=json.loads(l)
            if 'log' in d and d['version'] in ('base15','base17','base21'): B[d['file'][4:10]].append((d['n'],100*d['util'],max(float(y) for y in re.findall(r'k\d+ ([\d.]+)%',d['log']))))
for i,m in ((0,'sets'),(1,'score'),(2,'block')):
    d=[S.mean(a[i] for a in V[f])-S.mean(b[i] for b in B[f]) for f in V if f in B]
    if len(d)>1: print('pooled',len(d),'files',m,'%.2f vs %.2f, diff %.3f +- %.3f'%(S.mean(S.mean(a[i] for a in V[f]) for f in V),S.mean(S.mean(b[i] for b in B[f]) for f in V),S.mean(d),S.stdev(d)/len(d)**.5))
