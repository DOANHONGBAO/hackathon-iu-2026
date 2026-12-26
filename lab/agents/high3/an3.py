import re,collections as C,statistics as S
from an1 import rows,ev,HI
X=[]
for r in rows:
    e=ev(r[5]['log'])
    if r[5]['sec']<200: continue
    rd=[(t,[(x[0],float(x[1])) for x in re.findall(r'(k\d+) ([\d.]+)%',s)]) for t,s in e if s.startswith('round') or s.startswith('stage1')]
    rd=[x for x in rd if len(x[1])==3]
    if len(rd)<4 or rd[0][0]>95: continue
    X.append((rd,r))
g=C.defaultdict(list)
for rd,r in X:
    b=rd[0][1]; gap=b[0][1]-b[1][1]; g[min(int(gap/.2),6)].append(rd[-1][1][0][1]-b[0][1])
print('gap 1-2 at stage 1 -> final minus stage-1 best')
for k,v in sorted(g.items()): print('%.1f+'%(k*.2),len(v),'%.2f sd %.2f'%(S.mean(v),S.stdev(v)))
# k test: exactly one of the top 3 has another k
for tmin in (80,110,135,160,185,210):
    c=C.Counter()
    for rd,r in X:
        w=[x for x in rd if x[0]>=tmin]
        if not w: continue
        b=w[0][1]; ks=[x[0] for x in b]
        if ks[0]!=ks[1]: c['leader k wins' if rd[-1][1][0][0]==ks[0] else 'other k wins']+=1
        gap=b[0][1]-b[1][1]
        if ks[0]!=ks[1] and gap<.3: c['  small gap: leader' if rd[-1][1][0][0]==ks[0] else '  small gap: other']+=1
    print(tmin,dict(c))
# residual: stage1 best vs final across seeds of a file
F=C.defaultdict(list)
for rd,r in X:
    if r[4]==4: F[r[2]].append((rd[0][1][0][1],rd[-1][1][0][1],rd[2][1][0][1]))
a=[];b=[];m=[]
for f,v in F.items():
    if len(v)<4: continue
    ma,mb,mm=[S.mean(x[i] for x in v) for i in range(3)]
    for x in v: a.append(x[0]-ma); b.append(x[1]-mb); m.append(x[2]-mm)
def cor(a,b): return sum(x*y for x,y in zip(a,b))/(sum(x*x for x in a)*sum(y*y for y in b))**.5
sl=sum(x*y for x,y in zip(a,b))/sum(x*x for x in a)
print('within a file: sd stage1 %.2f, sd final %.2f, corr %.2f slope %.2f; round2 vs final corr %.2f'%(S.pstdev(a),S.pstdev(b),cor(a,b),sl,cor(m,b)),len(a))
# final gain in last rounds: chance that the best block improves by >.05 in each 23 s and mean improvement; by density relative
