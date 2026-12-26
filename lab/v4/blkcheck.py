# are the saved best blocks free of overlaps (periodic copies included)
import json,sys,glob,numpy as np
from shapely.geometry import Polygon; from shapely import affinity; from shapely.strtree import STRtree
D='../../data/extracted/ITHackathon-main/train/set_%s.json'; C={}; N=bad=0
def shapes(f):
    if f not in C:
        S=[]
        for x in json.load(open(D%f))['pieces']: g=Polygon(x['vertices']); c=g.centroid; S.append(affinity.translate(g,-c.x,-c.y))
        C[f]=S
    return C[f]
R=[(r['file'],r['arm'],r['seed'],r['best'][0]) for p in ('thr_skel.jsonl','thr_hop.jsonl') for r in map(json.loads,open(p)) if r.get('best')]
for p in glob.glob('../../kaggle/real/results/spade-ideas-r3[67]-*/*.jsonl'):
    for l in open(p):
        r=json.loads(l)
        if r.get('best'): R+=[(r['file'][-11:-5] if r['file'].endswith('.json') else r['file'],r['arm'],r['seed'],b) for b in r['best'][:1]]
for f,a,s,b in R:
    S=shapes(f); W=b['w']; G=[]
    for q in b['pls']:
        t,(r,x,y)=q[0],(q[1:] if len(q)==4 else (q[1][0],*q[1][1])); G.append(affinity.translate(affinity.rotate(S[t],r,origin=(0,0),use_radians=True),x%W,y))
    A=G+[affinity.translate(g,W,0) for g in G]+[affinity.translate(g,-W,0) for g in G]; T=STRtree(A); o=[]
    for i,g in enumerate(G):
        for j in T.query(g):
            if j!=i and (j>i): z=g.intersection(A[j]).area; o+= [(round(z),round(g.area))] if z>1 else []
    N+=1
    if o: bad+=1; print(f,a,s,'k',b['k'],'overlaps',o[:4])
print(N,'blocks checked,',bad,'with overlaps')
