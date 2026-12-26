# paired comparison of the arms of Kaggle rounds: python an_kag.py ROUND.. ; every arm against 'no', same file and seed
import json,glob,re,sys,statistics as S,collections
def blk(x): return max([float(v) for v in re.findall(r'k\d+ ([\d.]+)%',x['log'])] or [0])
for r in sys.argv[1:]:
    R=[json.loads(l) for p in glob.glob(f'kaggle/real/results/spade-ideas-r{r}-*/*.jsonl') for l in open(p)]
    D=collections.defaultdict(dict)
    for x in R: D[x['arm']][(x['file'],x['seed'])]=x
    print(f'r{r}: {len(R)} runs, {len({x["file"] for x in R})} files, valid {sum('"valid": true' in x['valid'] for x in R)}')
    for a in D:
        K=sorted(k for k in D[a] if k in D['no']); A,B=[D[a][k] for k in K],[D['no'][k] for k in K]
        o=f'  {a:5} {len(K)} pairs, score {100*S.mean(x["util"] for x in A):.2f}, sets {sum(x["n"] for x in A)}, block {S.mean(map(blk,A)):.2f}'
        if a!='no':
            d=[100*(x['util']-y['util']) for x,y in zip(A,B)]; b=[blk(x)-blk(y) for x,y in zip(A,B)]; e=len(K)**.5
            o+=f'; against no {S.mean(d):+.2f} +- {S.stdev(d)/e:.2f} (more {sum(x["n"]>y["n"] for x,y in zip(A,B))}, fewer {sum(x["n"]<y["n"] for x,y in zip(A,B))}), block {S.mean(b):+.2f} +- {S.stdev(b)/e:.2f}'
        print(o)
