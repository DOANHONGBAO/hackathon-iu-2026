import json,glob,re
R=[]
for p in glob.glob('kaggle/real/results/spade-ideas-r6-*/*.jsonl'):
    for l in open(p,encoding='utf-8'):
        d=json.loads(l)
        if d['version']!='new5': continue
        k=[float(x) for _,x in re.findall(r'k(\d+) ([\d.]+)%',d['log'])]
        if not k: continue
        m=max(k)/100; R.append((m*d['ub']-d['n'],d['file'][4:10],d['n'],d['ub'],100*m,100*(d['n']+1)/d['ub'],100*d['util'],re.findall(r'(\d+) mm too long|(n=\d+ \(ends\))|(spare [-\d.]+%)',d['log'])))
R.sort(reverse=True); N=len(R)
print('files',N,'score %.2f density %.2f'%(sum(r[6] for r in R)/N,sum(r[4] for r in R)/N))
print('left-over sets (density*ub-n) mean %.2f'%(sum(r[0] for r in R)/N))
S=lambda e:sum(100*int(max(r[2],r[4]/100*r[3]*1+e))/r[3] for r in R)/N
print('score if n=floor(density*ub+e):',{e:round(S(e),2) for e in(-.3,-.1,0,.1,.2,.3,.5)})
# same with block density raised
for g in (0,.5,1,1.5,2): print('density +%.1f, end loss as now'%g, round(sum(100*max(r[2],int((r[4]+g)/100*r[3]+ .0))/r[3] for r in R)/N,2))
for r in R: print('%s n%3d left %.2f dens %.2f need %.2f short %.2f util %.2f %s'%(r[1],r[2],r[0],r[4],r[5],r[5]-r[4],r[6],[''.join(x) for x in r[7]][-3:]))
