import json,sys,math
from shapely.geometry import Polygon,box
from shapely import affinity
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
fid,f,out=sys.argv[1:4]
I=json.load(open(f'data/extracted/ITHackathon-main/train/set_{fid}.json')); B=[Polygon(p['vertices']) for p in I['pieces']]
j=json.load(open(f)); print('n',j['n'],'l',j['l'],[round(s['over'],1) for s in j['sheets']])
s=j['sheets'][0]; L=j['l']+s['over']
P=[]
for i,r,x,y in s['pls']:
    c=B[i].centroid; P.append((i,affinity.translate(affinity.rotate(affinity.translate(B[i],-c.x,-c.y),r,origin=(0,0),use_radians=True),x,y)))
b=[p.bounds for _,p in P]; print('bounds',min(x[0] for x in b),min(x[1] for x in b),max(x[2] for x in b),max(x[3] for x in b))
w=50; n=int(L//w)+1; S=[0]*n
for _,p in P:
    for k in range(max(0,int(p.bounds[0]//w)),min(n-1,int(p.bounds[2]//w))+1): S[k]+=p.intersection(box(w*k,0,w*k+w,1500)).area
W=[w*1500-x for x in S]; W[-1]-= (n*w-L)*1500
mid=sum(W[20:-20])/((n-40)*w)
print('waste/mm mid %.1f mm2 -> %.2f %%'%(mid,mid/15))
import itertools
acc=0;o=[]
for k in range(20): acc+=W[k]-mid*w; o.append('%.1f'%(acc/1500))
print('left excess mm cumulative per 50mm',*o)
acc=0;o=[]
for k in range(20):
    ww=w if k else L-(n-1)*w
    acc+=W[-1-k]-mid*ww; o.append('%.1f'%(acc/1500))
print('right',*o)
fig,ax=plt.subplots(1,2,figsize=(20,16))
for a,(x0,x1) in zip(ax,((0,1100),(L-1100,L))):
    for i,p in P:
        if p.bounds[2]>x0 and p.bounds[0]<x1: a.fill(*p.exterior.xy,fc=plt.cm.tab20(i%20),ec='k',lw=.5)
    a.set_xlim(x0,x1);a.set_ylim(0,1500);a.set_aspect('equal')
plt.tight_layout();plt.savefig(out,dpi=60)
