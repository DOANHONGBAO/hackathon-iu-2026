# overlaps inside the recorded N+1 sheets (before the last squeeze): which pieces, how deep
import json,glob,sys,re,numpy as np
from shapely.geometry import Polygon; from shapely import affinity; from shapely.strtree import STRtree
D='../../data/extracted/ITHackathon-main/train/set_%s.json'
for p in sorted(sys.argv[1:] or glob.glob('sq/*.json')):
    f=re.search(r'(\d{6})',p)[1]; P=json.load(open(D%f))['pieces']; S=[]
    for x in P:
        g=Polygon(x['vertices']); c=g.centroid; S.append(affinity.translate(g,-c.x,-c.y))
    A=np.array([g.area for g in S]); d=json.load(open(p)); out=[]
    for s in d['sheets'][::2]:
        G=[affinity.translate(affinity.rotate(S[t],r,origin=(0,0),use_radians=True),x,y) for t,r,x,y in s['pls']]; T=STRtree(G); bad=[]
        for i,g in enumerate(G):
            for j in T.query(g):
                if j>i:
                    a=g.intersection(G[j]).area
                    if a>1: bad.append((a,i,int(j)))
        bad.sort(reverse=True); out.append((round(s['over'],1),len(bad),[(round(a),'%d%%/%d%%'%(100*A[s['pls'][i][0]]/A.max(),100*A[s['pls'][j][0]]/A.max()),'x %.0f'%s['pls'][j][2]) for a,i,j in bad[:3]]))
    print(re.split(r'[\\/]',p)[-1],'n',d['n']); [print('    over %.1f: %d overlaps'%o[:2],o[2]) for o in out]
