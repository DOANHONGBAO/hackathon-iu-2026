import json,re,sys,collections
t=json.loads(json.load(open('poll.tmp',encoding='utf-8'))['content'][0]); s=''.join(x for o in t['outputs'] for x in o.get('text',[])); L=[l for l in s.splitlines() if l.startswith('{')]
if L: open('results_colab.jsonl','w').write('\n'.join(L)+'\n')
G=collections.defaultdict(dict)
for l in L:
    d=json.loads(l); G[d['file']][d['version']]=(d.get('n',0),max([float(x) for x in re.findall(r'k\d+ ([\d.]+)%',d.get('log',''))] or [0]),d.get('util',0),(d.get('check') or {}).get('valid'))
P=[v for v in G.values() if len(v)==2 and all(x[1]>0 for x in v.values())]; V=('symco','symcocmp')
print(len(L),'results',len(P),'pairs sets',[sum(p[k][0] for p in P) for k in V],'util',[round(100*sum(p[k][2] for p in P)/len(P),2) for k in V],'dens',[round(sum(p[k][1] for p in P)/len(P),2) for k in V],'wins',sum(p[V[1]][1]>p[V[0]][1] for p in P),'invalid',sum(not x[3] for p in P for x in p.values()))
