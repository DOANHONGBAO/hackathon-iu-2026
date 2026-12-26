import json,glob,re
import numpy as np
R=[]
for p in glob.glob('kaggle/real/results/spade-ideas-r6-*/*.jsonl'):
    for l in open(p,encoding='utf-8'):
        d=json.loads(l)
        if d['version']!='new5': continue
        k=[(float(x),b) for b,x in re.findall(r'k(\d+) ([\d.]+)%',d['log'])]; m=max(k) if k else (float('nan'),'?')
        t=json.load(open('data/extracted/ITHackathon-main/train/'+d['file'],encoding='utf-8'))
        st=re.findall(r'starts (\d+)',d['log']); hp=re.findall(r'hops (\d+)',d['log'])
        R.append((100*d['util'],d['file'][4:10],d['n'],d['ub'],m[0],m[1],100*(d['n']+1)/d['ub'],st[-1] if st else '-',hp[-1] if hp else '-',re.findall(r'ends n=[^;]*|\d+ mm too long|global[^;]*',d['log'])[-3:]))
        if len(R)==1: print({k:(type(v).__name__,len(v) if hasattr(v,'__len__') else v) for k,v in t.items()}, str(t)[:500])
R.sort(); print('util file n ub dens k need(n+1) starts hops')
for r in R: print('%.2f %s %3d %6.2f %.2f k%s need %.2f loss-int %.2f %s %s %s'%(r[:7]+(r[4]-r[0],)+r[7:]))
A=np.array([[r[0],r[4],r[3]] for r in R if r[4]==r[4]]); print('corr util-dens %.2f util-ub %.2f dens-ub %.2f'%(np.corrcoef(A.T)[0,1],np.corrcoef(A.T)[0,2],np.corrcoef(A.T)[1,2]))
for lo,hi in [(0,15),(15,25),(25,35),(35,99)]:
    q=A[(A[:,2]>=lo)&(A[:,2]<hi)]; 
    if len(q): print('ub',lo,hi,len(q),'util %.2f dens %.2f'%tuple(q.mean(0)[:2]))
