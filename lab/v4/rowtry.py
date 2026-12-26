# rowtry.py EXE FILE N SECONDS THREADS SEED : strips in full rows at the top, the rest solved on the narrower fabric, leftover strips put into free room
import json,sys,subprocess,os,re,math,numpy as np
sys.path.insert(0,'work/v4'); sys.path.insert(0,'bench')
from rowplan import *
from shapely.geometry import Polygon,box as bx
from shapely.strtree import STRtree
from shapely import affinity
exe,f,n,sec,th,seed=sys.argv[1],sys.argv[2],int(sys.argv[3]),sys.argv[4],sys.argv[5],sys.argv[6]
I,A,T=load(f); L,W=I['L'],I['W']; now,(d,ids,nr,W1,left)=plan(f,n); print(f,'n',n,'rows',nr,'types',ids,'free width',W1,'leftover',left,'needs %.2f instead of %.2f'%(100*d,100*now),flush=True)
J=dict(I,W=float(W1),pieces=[q for i,q in enumerate(I['pieces']) if i not in ids]); name=f'work/v4/tryn/row_{f}_{seed}'; json.dump(J,open(name+'_in.json','w'))
o=subprocess.run([exe,name+'_in.json','--mode','periodic','--time',sec,'--threads',th,'--seed',seed,'--sym','--coarse','0,90,180,270','--compact','--fast','--race','--ends','--out',name+'_part.json'],capture_output=True,text=True).stdout
print('rest: sets',re.search(r'"n":(\d+)',o)[1],'block %.2f'%max(float(x) for x in re.findall(r'k\d+ ([\d.]+)%',o)),re.findall(r'ends n=\d+ spare [-\d.]+%|\d+ mm too long',o)[-2:],flush=True)
P=json.load(open(name+'_part.json'))['placements']; m=min(n,len({p['set_id'] for p in P})); sid={s:i+1 for i,s in enumerate(sorted({p['set_id'] for p in P})[:m])}
P=[dict(p,set_id=sid[p['set_id']]) for p in P if p['set_id'] in sid]
def flat(v): # the strip turned so that its long side lies along x, corner at 0,0
    g=Polygon(v); c=list(g.minimum_rotated_rectangle.exterior.coords); e=max(((c[i],c[i+1]) for i in (0,1)),key=lambda e:math.dist(*e)); a=math.degrees(math.atan2(e[1][1]-e[0][1],e[1][0]-e[0][0])); q=affinity.rotate(Polygon(v),-a,origin=(0,0)); b=q.bounds; return np.array(affinity.translate(q,-b[0],-b[1]).exterior.coords[:-1])
G={i:flat(I['pieces'][i]['vertices']) for i in ids}; Q={t[0]:t for t in T}
it=[(Q[i][1],Q[i][2],i) for i in ids for _ in range(m*Q[i][3])]; R=sorted(rows(it,L),key=lambda r:-r['used']); keep,rest=R[:nr],[x for r in R[nr:] for x in r['it']]
cnt={i:0 for i in ids}
def put(i,v): P.append(dict(set_id=cnt[i]//Q[i][3]+1,piece_id=I['pieces'][i]['id'],vertices=[[float(a),float(b)] for a,b in v])); cnt[i]+=1
y=W-.005
for r in keep:
    x=.005; y-=r['h']
    for t in r['it']: put(t[2],G[t[2]]+[x,y]); x+=t[0]+1.01
    y-=1.01
polys=[Polygon(p['vertices']) for p in P]; miss=0
for t in sorted(rest,key=lambda t:-t[0]): # brute force: any position and angle with 1 mm of room
    tr=STRtree(polys); ok=False
    for a in range(0,180,3):
        q=affinity.rotate(Polygon(G[t[2]]),a,origin=(0,0)); b=q.bounds; q=affinity.translate(q,-b[0],-b[1]); w,h=q.bounds[2],q.bounds[3]
        xs=np.arange(L-.005-w,0,-4)
        for x in xs:
            for yy in np.arange(.005,W-h,6):
                z=affinity.translate(q,x,yy)
                if not len(tr.query(z,predicate='dwithin',distance=1.001)): put(t[2],np.array(z.exterior.coords[:-1])); polys.append(z); ok=True; break
            if ok or x<L-700: break
        if ok: break
    miss+=not ok
print('leftover strips not placed',miss)
json.dump({'placements':P},open(name+'.json','w'))
from validate import check
c=check(I,{'placements':P}); print('RESULT',f,'seed',seed,'complete sets',c['n'],'score %.2f'%(100*c['util']),'valid',c['valid'],'gap %.4f'%c['mingap'],c['errors'][:3])
