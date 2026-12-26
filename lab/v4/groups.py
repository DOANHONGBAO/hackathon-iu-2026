import re,json,statistics as S,glob
from shapely.geometry import Polygon
P=lambda f:{l[:6]:(int(re.search(r'n":(\d+)',l)[1]),float(re.search(r'util":([\d.]+)',l)[1])*100,float(re.search(r'best ([\d.]+)',l)[1])) for l in open('work/v4/'+f) if 'util' in l}
R=[{**P('t8.txt'),**P('t8b.txt')},P('t8old_2.txt'),P('t8all_1.txt'),P('t8all_2.txt')]; F=sorted(R[0]); T={}
for f in F:
    d=json.load(open(f'data/extracted/ITHackathon-main/train/set_{f}.json'))['pieces']; g=[(Polygon(p['vertices']),p['quantity']) for p in d]; A=sum(p.area*q for p,q in g)
    n=S.mean(r[f][0] for r in R); need=(max(r[f][0] for r in R)+1)*A/9e4
    T[f]=dict(n=n,score=S.mean(r[f][1] for r in R),block=S.mean(r[f][2] for r in R),need=need,hull=sum(p.area*q for p,q in g)/sum(p.convex_hull.area*q for p,q in g),long=max(max(p.minimum_rotated_rectangle.exterior.coords[i][0]**0*Polygon(p).length*0+((p.minimum_rotated_rectangle.exterior.coords[i][0]-p.minimum_rotated_rectangle.exterior.coords[i+1][0])**2+(p.minimum_rotated_rectangle.exterior.coords[i][1]-p.minimum_rotated_rectangle.exterior.coords[i+1][1])**2)**.5 for i in (0,1)) for p,q in g))
for lo,hi in ((5,12.5),(12.5,22.5),(22.5,36.5),(36.5,99)):
    v=[t for t in T.values() if lo<=t['n']<hi]; print(f'{lo}-{hi} sets: files {len(v)} score {S.mean(t["score"] for t in v):.2f} block {S.mean(t["block"] for t in v):.2f} loss {S.mean(t["block"]-t["score"] for t in v):.2f} density needed for one more set {S.mean(t["need"] for t in v):.1f}; within .6 of it: {sum(t["need"]-t["block"]<.6 for t in v)}')
def corr(x,y):
    a,b=S.mean(x),S.mean(y); return sum((u-a)*(v-b) for u,v in zip(x,y))/(sum((u-a)**2 for u in x)*sum((v-b)**2 for v in y))**.5
V=list(T.values()); print('block density vs area/hull %.2f, vs longest piece %.2f'%(corr([t['block'] for t in V],[t['hull'] for t in V]),corr([t['block'] for t in V],[t['long'] for t in V])))
V.sort(key=lambda t:t['hull']); print('block of the 10 most concave %.2f, 10 least %.2f'%(S.mean(t['block'] for t in V[:10]),S.mean(t['block'] for t in V[-10:]))); V.sort(key=lambda t:-t['long']); print('10 longest pieces %.2f (from %.0f mm), 10 shortest %.2f'%(S.mean(t['block'] for t in V[:10]),V[9]['long'],S.mean(t['block'] for t in V[-10:])))
late=[];
for p in glob.glob('work/v4/t8all_[12]/*.txt'):
    m=re.findall(r'([\d.]+)s n=(\d+)',open(p).read())
    if m: b=max(int(n) for _,n in m); late.append(min(float(t) for t,n in m if int(n)==b))
print(len(late),'runs; last set found after s: quartiles',[round(x) for x in S.quantiles(late,n=4)],'after half the time:',sum(x>146 for x in late))
