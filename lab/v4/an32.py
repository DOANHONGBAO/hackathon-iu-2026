import json,glob,numpy as np,collections,re
R=[json.loads(l) for f in glob.glob('D:/NCKH/HACKATHON-IU-2026/kaggle/real/results/spade-ideas-r32-*/results_*.jsonl') for l in open(f)]; D=collections.defaultdict(dict)
for r in R:
    if 'error' in r or 'dens' not in r: print('ERR',r['file'],r['seed'],r['arm'],r.get('error','no block')); continue
    D[r['file'],r['seed']][r['arm']]=r
K=[k for k in D if len(D[k])==2]; near=json.load(open('D:/NCKH/HACKATHON-IU-2026/work/v4/lib/near20.json')); b=lambda r:100*max(d for _,d in r['dens'])
print(len(R),'runs,',len(K),'pairs, all valid',all('"valid": true' in r.get('valid','') for r in R if 'n' in r))
F=sorted({k[0] for k in K}); T=[]
for f in F:
    s=[k for k in K if k[0]==f]; g=lambda a,h:np.mean([h(D[k][a]) for k in s]); w=[]
    for k in s:
        L=2*len(D[k]['lib']['starts']); m=re.findall(r'best starts \[([^\]]*)\]',D[k]['lib']['log']); w.append(('lib' if m and int(m[-1].split(',')[0])<L else 'own') if m else '?')
    T.append((g('no',lambda r:100*r['util']),g('lib',lambda r:100*r['util']),g('no',lambda r:r['n']),g('lib',lambda r:r['n']),g('no',b),g('lib',b),near[f][0][1])); print(f,'seeds',len(s),'sets %.1f -> %.1f  score %.2f -> %.2f  block %.2f -> %.2f (%+.2f)  nearest mismatch %.2f'%(T[-1][2],T[-1][3],T[-1][0],T[-1][1],T[-1][4],T[-1][5],T[-1][5]-T[-1][4],T[-1][6]),'best line from',w)
T=np.array(T); se=lambda x:x.std(ddof=1)/len(x)**.5; d=T[:,1]-T[:,0]; e=T[:,5]-T[:,4]; print('%d files: score %.2f -> %.2f (%+.2f +- %.2f), sets %.1f -> %.1f, block %.2f -> %.2f (%+.2f +- %.2f), corr of block gain with mismatch %.2f'%(len(T),T[:,0].mean(),T[:,1].mean(),d.mean(),se(d),T[:,2].sum(),T[:,3].sum(),T[:,4].mean(),T[:,5].mean(),e.mean(),se(e),np.corrcoef(e,T[:,6])[0,1]))
