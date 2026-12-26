# Score on the 20 standard files if the block density rose by x points and both sheet ends cost c mm in total
import json,glob,re,math,statistics as S
R=[]
for p in glob.glob('kaggle/real/results/spade-ideas-r9-*/*.jsonl'):
    for l in open(p,encoding='utf-8'):
        d=json.loads(l)
        if d['version']!='xch9': continue
        k=[float(x) for x in re.findall(r'k\d+ ([\d.]+)%',d['log'])]; R.append((d['file'],d['n'],100*d['util'],max(k)))
print(len(R),'runs, measured',round(S.mean(r[2] for r in R),2))
print('end mm   '+' '.join(f'+{x:<5}' for x in (0,.5,1,1.5,2,2.5,3)))
for c in (0,15,25,35,50):
    print(f'{c:<8}',' '.join('%6.2f'%S.mean(max(n,math.floor((6000-c)/6000*(dn+x)/(u/n)+1e-9))*u/n for f,n,u,dn in R) for x in (0,.5,1,1.5,2,2.5,3)))
