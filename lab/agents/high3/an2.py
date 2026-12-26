import re,collections as C,statistics as S
from an1 import rows,ev,HI
def track(rd):
    # returns for each earlier round the rank of the later winner (0..2, 3 = outside the three shown, None = ambiguous)
    k,v=rd[-1][1][0]; out=[0]
    for r in range(len(rd)-2,-1,-1):
        b=rd[r][1]; nx=rd[r+1][1]
        if (k,v) in b: out.append(b.index((k,v))); continue
        cand=[x for x in b if x[0]==k and x[1]<v]
        rem=list(nx); c2=[]
        for x in cand:
            if x in rem: rem.remove(x)
            else: c2.append(x)
        if not c2: out.append(3); 
        elif len(c2)==1 : out.append(b.index(c2[0]))
        else: out.append(b.index(c2[0])) # best guess: the best one
        if out[-1]==3: 
            out+= [3]*(r); break
        k,v=b[out[-1]]
    return out[::-1]
res=C.defaultdict(C.Counter); xs=[]
for hi in (0,1,2):
  xs=[];res=C.defaultdict(C.Counter)
  for r in rows:
    if r[2] in HI and hi==0 or hi==1 and r[2] not in HI: continue
    e=ev(r[5]['log'])
    if r[5]['sec']<200: continue
    rd=[(t,[(x[0],float(x[1])) for x in re.findall(r'(k\d+) ([\d.]+)%',s)]) for t,s in e if s.startswith('round') or s.startswith('stage1')]
    rd=[x for x in rd if x[1]]
    if len(rd)<4 or rd[0][0]>95: continue
    o=track(rd)
    for (t,b),q in zip(rd,o): res[int((t-60)//23)*23+72][q]+=1
    d=rd[0][1]; f=rd[-1][1][0]
    if len(d)==3: xs.append((d[0][1],d[1][1],f[1],f[0]==d[0][0]))
  print(['low','high','all'][hi],'rank (0,1,2,3=outside) of the later winner by time')
  for t,c in sorted(res.items()): n=sum(c.values()); print(t,n,[round(c[q]/n,2) for q in range(4)])
  print('n',len(xs),'final - stage1 best: mean %.2f sd %.2f'%(S.mean(x[2]-x[0] for x in xs),S.stdev(x[2]-x[0] for x in xs)),'gap 1-2 mean %.2f'%S.mean(x[0]-x[1] for x in xs))
