# share of the set area in pieces that pack well end to end in a row, and the room a pattern wastes on them
import json,glob,numpy as np,sys
from shapely.geometry import Polygon
F40={l.strip() for l in open('kaggle/real/dataset_ideas_1/tests.txt').read().split()}
def box(v):
    g=Polygon(v); c=list(g.minimum_rotated_rectangle.exterior.coords); a=np.hypot(c[0][0]-c[1][0],c[0][1]-c[1][1]); b=np.hypot(c[1][0]-c[2][0],c[1][1]-c[2][1]); return g.area,max(a,b),min(a,b)
R=[]
for p in sorted(glob.glob('data/extracted/ITHackathon-main/train/*.json')):
    I=json.load(open(p)); A=S=0; T=[]
    for q in I['pieces']:
        if 'vertices' not in q: A+=np.pi*q['radius']**2*q['quantity']; continue
        a,l,w=box(q['vertices']); A+=a*q['quantity']
        if a/(l*w)>.93 and l>150: S+=a*q['quantity']; T.append((round(l),round(w),q['quantity'],round(a/l/w,2)))
    R.append((p[-10:-5],S/A,A,T))
s=np.array([r[1] for r in R]); print(len(R),'files; share of area in long near-rectangles: none %d, >3%% %d, >5%% %d, >10%% %d, >20%% %d, mean %.3f'%((s==0).sum(),(s>.03).sum(),(s>.05).sum(),(s>.1).sum(),(s>.2).sum(),s.mean()))
f20={'%06d'%int(x) for x in open('bench/files20.txt').read().split()}
for r in R:
    if ('0'+r[0]) in f20 or r[0] in {x[-9:-4] if '.' in x else x[-5:] for x in F40}: print(r[0],'%.3f'%r[1],r[3])
