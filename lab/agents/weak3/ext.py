import json,sys,math
from collections import defaultdict,Counter
from shapely.geometry import Polygon
for fid,f in [a.split('=') for a in sys.argv[1:]]:
    I=json.load(open(f'data/extracted/ITHackathon-main/train/set_{fid}.json')); ids={p['id']:i for i,p in enumerate(I['pieces'])}; S=sum(Polygon(p['vertices']).area*p['quantity'] for p in I['pieces'])/1500
    ps=[]
    for p in json.load(open(f))['placements']:
        i=ids[p['piece_id']]; V=I['pieces'][i]['vertices']; U=p['vertices']; c=Polygon(V).centroid
        z=sum(complex(b[0]-U[0][0],b[1]-U[0][1])*complex(a[0]-V[0][0],a[1]-V[0][1]).conjugate() for a,b in zip(V[1:],U[1:])); z/=abs(z)
        t=complex(*U[0])+z*(complex(c.x,c.y)-complex(*V[0])); ps.append((i,math.atan2(z.imag,z.real)%(2*math.pi),t.real-.01,t.imag-.01))
    g=defaultdict(list)
    for i,r,x,y in ps: g[(i,round(r,3),round(y,1))].append((x,r,y))
    d=Counter()
    for v in g.values():
        v.sort()
        for a,b in zip(v,v[1:]): d[round(b[0]-a[0],1)]+=1
    w0=d.most_common(1)[0][0]
    ws=[b[0]-a[0] for v in g.values() for a,b in zip(v,v[1:]) if abs(b[0]-a[0]-w0)<.06]; w=sum(ws)/len(ws); k=round(w/S*.88)
    pl=[];seen=[]
    for i,r,x,y in ps:
        if not 2000<=x<2000+w+1: continue
        if any(a==i and abs((x-c+w/2)%w-w/2)<.05 and abs(y-e)<.05 for a,c,e in seen): continue
        seen.append((i,x,y)); pl.append((i,r,(x-2000)%w,y))
    c=Counter(p[0] for p in pl); ok=all(c[i]==k*p['quantity'] for i,p in enumerate(I['pieces']))
    print(fid,'w',w,'k',k,'dens %.2f'%(k*S/w*100),ok,len(pl))
    if ok: json.dump([{'k':k,'w':w,'pls':pl}],open(f'agents/weak3/blk/{fid}.json','w'))
