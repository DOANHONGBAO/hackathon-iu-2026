"""Synthetic inputs for cases the statement allows but the training set does not contain."""
import json, math, os, random
from shapely.geometry import Polygon
from shapely import affinity
random.seed(7); D='data/stress'; os.makedirs(D, exist_ok=True)
def blob(n, r, rough=.25, sx=1.0):
    ph=[random.uniform(0,6.28) for _ in range(5)]; am=[random.uniform(0,rough/(k+1)) for k in range(5)]
    return [[r*sx*(1+sum(a*math.cos((k+2)*t+p) for k,(a,p) in enumerate(zip(am,ph))))*math.cos(t), r*(1+sum(a*math.cos((k+2)*t+p) for k,(a,p) in enumerate(zip(am,ph))))*math.sin(t)] for t in (2*math.pi*i/n for i in range(n))]
def poly(v,q):
    v=[[round(x,6),round(y,6)] for x,y in v]; p=Polygon(v); assert p.is_valid and p.area>0
    if not p.exterior.is_ccw: v=v[::-1]
    return dict(quantity=q,vertices=v)
def rect(w,h,q=1): return poly([[0,0],[w,0],[w,h],[0,h]],q)
def U(w,h,t,q=1): return poly([[0,0],[w,0],[w,h],[w-t,h],[w-t,t],[t,t],[t,h],[0,h]],q)
def star(r,q=1): return poly([[ (r if i%2==0 else .4*r)*math.cos(math.pi*i/5),(r if i%2==0 else .4*r)*math.sin(math.pi*i/5)] for i in range(10)],q)
C=lambda r,q=1: dict(quantity=q,radius=r)
S={
 'example':[rect(60,80,2),C(50)],
 'circles_only':[C(150,2),C(90,3),C(40,4)],
 'one_circle':[C(200)],
 'mixed_circles':[C(120,2),poly(blob(60,150),2),U(300,200,50),C(30,4)],
 'verts256_types30':[poly(blob(256,random.uniform(50,130)),2 if i<10 else 1) for i in range(30)],
 'concave':[U(400,350,60,2),star(160,2),U(250,200,30,2),rect(150,40,4)],
 'long_strips':[rect(5990,60,1),rect(1490,50,2),rect(800,30,3)],
 'full_height':[rect(700,1500,1)],
 'exact_full':[rect(6000,1500,1)],
 'too_big_area':[rect(3500,1400,2)],
 'too_long_piece':[rect(6100,20,1)],
 'diagonal_only':[rect(6080,5,1)],
 'one_set_tight':[rect(2990,740,4)],
 'tiny_many':[poly(blob(20,12),20),C(8,20)],
 'single_point_ub':[C(1,1)],
 'collinear':[poly([[0,0],[50,0],[100,0],[200,0],[200,100],[100,100],[0,100]],3)],
 'thin_triangles':[poly([[0,0],[500,0],[500,20]],4),poly([[0,0],[300,5],[0,60]],4)],
}
for n,p in S.items():
    for i,x in enumerate(p): x['id']=f'p{i}'
    json.dump(dict(L=6000,W=1500,pieces=p),open(f'{D}/{n}.json','w'))
print(len(S),'files; pieces/set',{n:sum(x['quantity'] for x in p) for n,p in S.items()})
