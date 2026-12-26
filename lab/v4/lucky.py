# the 87.03 run (t8c) against the other four runs on the same 20 files, stage by stage
import re,numpy as np,json,sys; sys.path.insert(0,'lib'); import tmpl
F=open('../../bench/files20.txt').read().split(); RUN=('t8c','t8','t8old_2','t8all_1','t8all_2'); X={}
for d in RUN:
    T={l[:6]:l for l in open(d+'.txt') if 'util' in l}
    for f in F:
        s=open(f'{d}/{f}.txt',encoding='utf-8',errors='replace').read(); G=tmpl.load(f'../../data/extracted/ITHackathon-main/train/set_{f}.json'); g=lambda p,k=1,z=0.: float(m[k]) if (m:=re.search(p,s)) else z
        R=[(float(a),float(re.search(r'([\d.]+)%',b)[1]),int(re.search(r'k(\d+)',b)[1])) for a,b in re.findall(r'([\d.]+)s round\d+ ([^;(]*)',s) if '%' in b]; h=re.findall(r'starts (\d+).*?hops (\d+) gained (\d+)',s); n=int(re.search(r'"n":(\d+)',T[f])[1]); b=float(re.search(r'best ([\d.]+)',T[f])[1])
        X[d,f]=dict(n=n,util=100*float(re.search(r'util":([\d.]+)',T[f])[1]),block=b,k=R[0][2] if R else 0,kend=R[-1][2] if R else 0,stage1=g(r'stage1 k\d+ ([\d.]+)%'),t1=g(r'([\d.]+)s stage1'),r1=R[0][1] if R else b,tr1=R[0][0] if R else 0,starts=int(h[-1][0]) if h else 0,hops=int(h[-1][1]) if h else 0,gained=int(h[-1][2]) if h else 0,full=6000/(G['area']/b/15),ends=re.findall(r'ends n=(\d+) spare (-?[\d.]+)%',s),miss=re.findall(r'([\d.]+) mm too long',s),won=re.findall(r'([\d.]+)s n=(\d+) \(ends\)',s),sec=g(r'"sec":([\d.]+)'))
        X[d,f]['spare']=100*(X[d,f]['full']-n)/n
print('run      score  sets block stage1 round1 starts hops gained endtries endwins  spare% used by last set')
for d in RUN: 
    v=[X[d,f] for f in F]; print('%-8s %.2f %d %.2f %.2f %.2f %.0f %.0f %.0f %.1f %.2f'%(d,np.mean([x['util'] for x in v]),sum(x['n'] for x in v),np.mean([x['block'] for x in v]),np.mean([x['stage1'] for x in v]),np.mean([x['r1'] for x in v]),np.mean([x['starts'] for x in v]),np.mean([x['hops'] for x in v]),np.mean([x['gained'] for x in v]),np.mean([len(x['ends']) for x in v]),np.mean([len(x['won']) for x in v])),'| t1 %.0f'%np.mean([x['t1'] for x in v]))
print('files where the count differs:')
for f in F:
    n=[X[d,f]['n'] for d in RUN]
    if len(set(n))>1:
        for d in RUN: x=X[d,f]; print(f,d,x['n'],'block %.2f (k%d->k%d) r1 %.2f, room for %.2f sets, end tries %s missed by %s mm, won %s'%(x['block'],x['k'],x['kend'],x['r1'],x['full'],x['ends'][-3:],x['miss'][-3:],x['won'][-2:]))
print('conversion: runs whose block has room (>=0 mm spare) for one more set than placed:',{d:sum(X[d,f]['full']>=X[d,f]['n']+1 for f in F) for d in RUN}); print('tight wins (last set with < .5%% spare):',{d:[(f,round(X[d,f]['spare'],2)) for f in F if X[d,f]['spare']<.5] for d in RUN})
