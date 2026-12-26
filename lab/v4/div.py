import sys; sys.path.insert(0,'bench')
from compare_sets import ours, stat
import glob, math, collections, statistics as st
T=[ours(f) for f in sorted(glob.glob('data/extracted/ITHackathon-main/train/*.json'))]
sig=lambda p:(round(p.area),round(p.length),len(p.exterior.coords))
C=collections.Counter(); S=collections.Counter()
for t in T:
    s={sig(p) for p,_,_ in t['P']}; C.update(s); S[frozenset(s)]+=1
print('distinct pieces',len(C),'pieces in >1 set',sum(v>1 for v in C.values()),'duplicate sets',sum(v-1 for v in S.values() if v>1))
ang=[]
for t in T:
    p=max(t['P'],key=lambda x:x[0].area)[0]; c=list(p.minimum_rotated_rectangle.exterior.coords); a,b=max(((c[0],c[1]),(c[1],c[2])),key=lambda e:math.dist(*e)); ang.append(math.degrees(math.atan2(b[1]-a[1],b[0]-a[0]))%180)
print('long axis of biggest piece, deg: near 0',sum(min(x,180-x)<15 for x in ang),'near 90',sum(abs(x-90)<15 for x in ang),'other',sum(min(x,180-x)>=15 and abs(x-90)>=15 for x in ang))
print('biggest piece length mm',[round(q) for q in st.quantiles([max(math.dist(*x) for x in zip(list(max(t['P'],key=lambda x:x[0].area)[0].minimum_rotated_rectangle.exterior.coords),list(max(t['P'],key=lambda x:x[0].area)[0].minimum_rotated_rectangle.exterior.coords)[1:])) for t in T],n=10)])
