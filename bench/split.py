# one-type regions + a mixed block of the other types against one mixed block of all types, without the loss at the borders
import json,glob,sys,statistics as S
R=[json.loads(l) for f in glob.glob(sys.argv[1]) for l in open(f,encoding='utf-8')]
base={r['file']:r['best'] for r in map(json.loads,open('bench/v4/grd1.jsonl',encoding='utf-8')) if r['variant']=='spade-180'}
bad=[r for r in R if 'error' in r]; print('runs',len(R),'errors',len(bad),[(r['file'],r['variant'],r['error'][-160:]) for r in bad[:4]],'invalid',sum(not r['ok'] for r in R if 'error' not in r))
X={(r['file'],r['variant']):r for r in R if 'error' not in r}; F=sorted({r['file'] for r in R}); out={1:[],2:[],3:[]}
print('file    mixed |  only1 only2 only3 (share) | rest1 rest2 rest3 | split1 split2 split3: change in density')
for f in F:
    g=lambda k:X.get((f,k+'-180')); line=f'{f[4:10]} {base[f]:5.1f}  | '
    line+=' '.join(f"{g(f'only{m}')['best']:.1f} ({100*g(f'only{m}')['share']:.0f}%)" if g(f'only{m}') else '   -   ' for m in (1,2,3))+' | '+' '.join(f"{g(f'rest{m}')['best']:.1f}" if g(f'rest{m}') else ' -  ' for m in (1,2,3))+' |'
    for m in (1,2,3):
        P=[g(f'only{i}') for i in range(1,m+1)]+[g(f'rest{m}')]
        if not all(P): line+='   -  '; continue
        assert abs(sum(p['share'] for p in P)-1)<1e-6
        d=1/sum(p['share']/p['best'] for p in P); out[m].append((f,d-base[f],6000*(1-base[f]/d))); line+=f' {d-base[f]:+5.2f}'
    print(line)
for m,o in out.items():
    if len(o)<2: continue
    d=[x[1] for x in o]; print(f'{m} own region(s): {len(o)} files, density {S.mean(d):+.2f} +- {S.stdev(d)/len(d)**.5:.2f} points, denser in {sum(x>0 for x in d)}; {S.mean(x[2] for x in o):+.0f} mm of fabric saved before borders = {S.mean(x[2] for x in o)/m:+.0f} mm per border; files saving over 60 mm per border: {sum(x[2]/m>60 for x in o)}')
b={}
for m,o in out.items():
    for f,_,s in o:
        for loss in (0,30,60,90): b.setdefault(loss,{}).setdefault(f,[0]).append(s-loss*m)
for loss,v in b.items(): print(f'border loss {loss} mm: best choice per file saves {S.mean(max(x) for x in v.values()):.0f} mm on average, more than 0 in {sum(max(x)>0 for x in v.values())}/{len(v)} files')
