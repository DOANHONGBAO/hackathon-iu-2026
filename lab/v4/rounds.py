# rounds.py VERSIONS... : per-file sets/density and means on files present in the last named version
import json,glob,re,sys,statistics as S
D={}
for p in glob.glob('kaggle/real/results/spade-ideas-r*-*/*.jsonl'):
    for l in open(p,encoding='utf-8'):
        d=json.loads(l)
        if d['version'] not in sys.argv[1:]: continue
        if 'util' not in d: print('bad',d['file'],d['version'],str(d.get('error'))[:200]); continue
        k=[float(x) for x in re.findall(r'k\d+ ([\d.]+)%',d.get('log',''))]
        D.setdefault(d['version'],{}).setdefault(d['file'][4:10],[]).append((d['n'],100*d['util'],max(k) if k else float('nan'),d['check']['valid'],d['wall']))
V=sys.argv[1:]; F=sorted(D[V[-1]]); print(len(F),'files')
for v in V:
    q=[[S.mean([x[i] for x in D[v][f] if x[i]==x[i]] or [float('nan')]) for i in range(3)] for f in F if f in D[v]]; dn=[x[2] for x in q if x[2]==x[2]]
    print(v,len(q),'runs',sum(len(D[v].get(f,[])) for f in F),'sets %.1f score %.2f dens %.2f'%(sum(x[0] for x in q),S.mean(x[1] for x in q),S.mean(dn)),'valid',all(x[3] for f in F for x in D[v].get(f,[])),'max wall',max(x[4] for f in F for x in D[v].get(f,[])))
for f in F: print(f,' | '.join(' '.join('%d/%.2f'%(x[0],x[2]) for x in D[v].get(f,[])) for v in V))
