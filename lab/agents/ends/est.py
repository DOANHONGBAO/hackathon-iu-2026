import json,re,glob
rows={}
for f in glob.glob('kaggle/**/*.jsonl',recursive=True)+glob.glob('kaggle/**/*.json',recursive=True)+glob.glob('work/v4/**/*.jsonl',recursive=True):
    try: T=open(f,encoding='utf8',errors='ignore').read()
    except Exception: continue
    if '"log"' not in T or 'stage1' not in T: continue
    n=0;H=[0]*6
    for l in T.splitlines():
        try: j=json.loads(l)
        except Exception: continue
        if not isinstance(j,dict) or 'log' not in j: continue
        d=[float(x) for x in re.findall(r'k\d+ ([\d.]+)%',j['log'])]
        if not d or not j.get('n'): continue
        m=(max(d)/100*j['ub']/(j['n']+1)-1)*100   # spare fabric for one more set
        n+=1
        for q,t in enumerate([0,.4,.6,.8,1.0]): H[q]+= m>=t
    if n>=20: rows[f]=(n,H)
for f,(n,H) in sorted(rows.items()): print(f,n,'spare>=0/.4/.6/.8/1.0:',H[:5])
