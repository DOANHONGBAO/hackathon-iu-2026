import re,json,collections as C,statistics as S
from an1 import rows,ev,HI
F=C.defaultdict(list)
for r in rows:
    e=ev(r[5]['log'])
    if r[5]['sec']<200: continue
    rd=[[(int(x[0]),float(x[1])) for x in re.findall(r'k(\d+) ([\d.]+)%',s)] for t,s in e if s.startswith('round') or s.startswith('stage1')]
    rd=[x for x in rd if len(x)==3]
    if len(rd)<4: continue
    F[r[2]].append((rd[-1][0],rd[0],r[5]['n']))
T=[]
for f,v in F.items():
    j=json.load(open('data/extracted/ITHackathon-main/train/set_%s.json'%f)); P=j['pieces']; nq=sum(p.get('quantity',1) for p in P)
    kk=sorted({x[0] for q in v for x in [q[0]]+q[1]}); k0=kk[0]
    c=C.Counter(q[0][0] for q in v); s1=C.Counter(x[0] for q in v for x in q[1])
    by={k:round(S.mean(q[0][1] for q in v if q[0][0]==k),2) for k in c}
    T.append((round(6000*1500/ (S.mean(q[0][1] for q in v)/100)*0+max(q[2] for q in v)),f,nq,len(v),dict(c),dict(s1),by,'HI' if f in HI else ''))
for t in sorted(T): print(*t)
