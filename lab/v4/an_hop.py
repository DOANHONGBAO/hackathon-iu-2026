import json,sys,numpy as np
t=int(sys.argv[1]); R={}
for l in open(sys.argv[2] if len(sys.argv)>2 else 'work/v4/thr_hop.jsonl'):
    r=json.loads(l)
    r['dens']=r['dens'] or [[0,float('nan')]]
    if r['time']==t: R[r['file'],r['seed'],r['arm']]=r
F=sorted({k[0] for k in R}); arms=[a for a in ('no','h12','h12w','late','cut','cut2','cutlate') if any(k[2]==a for k in R)]; seeds=sorted({k[1] for k in R}); print('valid',all(r['valid'] for r in R.values()),len(R),'runs')
for s in seeds:
    for f in F: print(s,f,' '.join('%s %d %.2f |'%(a,R[f,s,a]['n'],100*R[f,s,a]['dens'][0][1]) for a in arms if (f,s,a) in R))
for a in arms[1:]:
    for S in [[s] for s in seeds]+[seeds]:
        K=[(f,s) for f in F for s in S if (f,s,a) in R and (f,s,'no') in R]
        if len(K)<3: continue
        d=np.array([100*(R[*k,a]['dens'][0][1]-R[*k,'no']['dens'][0][1]) for k in K]); u=np.array([100*(R[*k,a]['util']-R[*k,'no']['util']) for k in K]); print(a,'seeds',S,len(K),'pairs: block %+.2f +- %.2f, score %+.2f, sets %+d'%(d.mean(),d.std(ddof=1)/len(d)**.5,u.mean(),sum(R[*k,a]['n']-R[*k,'no']['n'] for k in K)))
