import json,glob,collections,math
R=[json.loads(l) for p in glob.glob('kaggle/results/perinest-shard-*/results_*.jsonl') for l in open(p,encoding='utf-8')]
d=collections.defaultdict(dict)
for r in R: d[int(r['file'][4:10])][r['mode']]=r
A=6000*1500
# consistency: WA = L*W - n*A_set, ub = same in both modes, n never above area bound
bad=0
for i,v in d.items():
    w,p=v['warm'],v['periodic']; aset=A/w['check']['ub']
    for r in (w,p):
        c=r['check']
        if abs(c['WA']-(A-c['n']*aset))>1 or c['n']>c['ub'] or c['n']!=r['n'] or c['mingap']<1-1e-6: bad+=1
    if abs(w['check']['ub']-p['check']['ub'])>1e-9: bad+=1
print('inconsistent',bad,'| min gap',min(r['check']['mingap'] for r in R))
print('max util warm/per',max(v['warm']['check']['util'] for v in d.values()),max(v['periodic']['check']['util'] for v in d.values()))
print('threads',collections.Counter(r['threads'] for r in R),'seeds',collections.Counter(r['seed'] for r in R),'same secs', [round(sum(v[m]['sec'] for v in d.values())/len(d),2) for m in('warm','periodic')])
# utilisation gap per file: how close are ties to a loss?
ties=[i for i,v in d.items() if v['warm']['check']['n']==v['periodic']['check']['n']]
print('ties',len(ties),'ties by n',sorted(collections.Counter(d[i]['warm']['check']['n'] for i in ties).items())[:30])
tag=collections.Counter()
for v in d.values():
    for k in ('exact tiling','failed','warm','fallback','panic','watchdog'): tag[k]+= k in v['periodic']['log']
print(tag)
for i in ties[:4]: print(i,d[i]['warm']['log'],'\n   ',d[i]['periodic']['log'])
