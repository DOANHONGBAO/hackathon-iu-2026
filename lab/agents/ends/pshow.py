import json
from collections import defaultdict
D=defaultdict(dict); seed=0
for l in open('D:/NCKH/HACKATHON-IU-2026/agents/ends/run/pipe.jsonl'):
    try: j=json.loads(l)
    except Exception: print('BAD',l[:200]); continue
    r=j['r']; D[(r['file'],r.get('seed',1))][j['v']]=(r,j['check'])
A=[]
for k,d in D.items():
    print(k[0],{v:(x[0]['n'],round(x[0]['util']*100,1),'valid' if 'valid: true' in x[1] else x[1][:60]) for v,x in d.items()})
    if len(d)==2: A.append((d['base'][0],d['ends'][0]))
if A: print('files',len(A),'sets',sum(a['n'] for a,b in A),sum(b['n'] for a,b in A),'util %.2f %.2f'%(sum(a['util'] for a,b in A)/len(A)*100,sum(b['util'] for a,b in A)/len(A)*100))
