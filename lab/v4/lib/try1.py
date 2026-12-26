# transfer 000806 <- 000040 / 000507: draw the solved layout and the rough start, measure overlap
import json, numpy as np, sys, time
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
from shapely.geometry import Polygon
from shapely.affinity import translate
import tmpl
D='../../../data/extracted/ITHackathon-main/train/'; H=1501.98
raw=lambda n:[np.array(p['vertices'],float) for p in json.load(open(D+f'set_{n}.json'))['pieces']]
def poly(vs,P,p):
    i,r,x,y=p; v=vs[i]-P[i]['c0']; c,s=np.cos(r),np.sin(r); return Polygon(v@np.array([[c,s],[-s,c]])+[x,y]).buffer(0)
def full(b,H): return b['pls']+[(i,r+np.pi,-x%b['w'],H-y) for i,r,x,y in b['pls']]
f='000806'; F=tmpl.load(D+f'set_{f}.json'); vf=raw(f); fig,ax=plt.subplots(2,2,figsize=(13,13)); rng=np.random.default_rng(0)
for a,g in zip(ax,('000040','000507')):
    G=tmpl.load(D+f'set_{g}.json'); vg=raw(g); B=[b for b in json.load(open(f'b_{g}.json')) if b['k']==2][0]
    print(g,'half',len(tmpl.pairs(B,H,None) or []),'of',len(B['pls'])); t=time.time(); S,lost=tmpl.carry(F,G,B,H,rng,.86); print('carry',round(time.time()-t,2),'s lost',lost)
    for q,vs,PP,pl,w,n in ((a[0],vg,G,B['pls'],B['w'],g),(a[1],vf,F,full(S,H),S['w'],f+' <- '+g)):
        for i,p in enumerate(PP['P']): p['c0']=p['c']
        L=[poly(vs,PP['P'],p) for p in pl]; tot=0
        L3=[(k,translate(o,d*w)) for k,o in enumerate(L) for d in(-1,0,1)]
        from shapely import STRtree
        T=STRtree([o for _,o in L3]); 
        for k,o in enumerate(L):
            for j in T.query(o):
                if L3[j][0]!=k: tot+=o.intersection(L3[j][1]).area/2
        for k,o in L3: q.fill(*o.exterior.xy,alpha=.5,fc=plt.cm.tab20(pl[k][0]%20),ec='k',lw=.5)
        q.set_xlim(0,w); q.set_ylim(-20,1520); q.set_aspect('equal'); q.set_title(f'{n}  overlap {100*tot/sum(o.area for o in L):.1f} % of the area')
plt.tight_layout(); plt.savefig('try1.png',dpi=60)
