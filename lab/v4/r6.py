import json,glob,collections
G=collections.defaultdict(dict)
for p in glob.glob('kaggle/real/results/spade-ideas-r6-*/*.jsonl'):
    for l in open(p,encoding='utf-8'):
        d=json.loads(l); G[d['file']][d['version']]=(d.get('n',0),100*d.get('util',0))
old={l.strip() for l in open('kaggle/btcnew20.txt')}
P=[(f,g) for f,g in sorted(G.items()) if len(g)==2]
print(len(G),'files',len(P),'pairs')
for nm,q in [('old20',[g for f,g in P if f not in old]),('new20',[g for f,g in P if f in old])]:
    if q: print(nm,len(q),'scc5 %.2f new5 %.2f'%tuple(sum(g[v][1] for g in q)/len(q) for v in('scc5','new5')))
U=sorted(g['new5'][1] for f,g in P); print('new5 min %.2f median %.2f max %.2f'%(U[0],U[len(U)//2],U[-1]),'>=85:',sum(u>=85 for u in U),'>=88:',sum(u>=88 for u in U))
print([(f[4:10],g['scc5'][0],g['new5'][0]) for f,g in P if g['scc5'][0]>g['new5'][0]])
