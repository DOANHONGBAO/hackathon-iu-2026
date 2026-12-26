# waste per 100 mm slab along the sheet for finished layouts
import json,sys,glob
from shapely.geometry import Polygon,box
for f in sys.argv[1:]:
    j=json.load(open(f)); P=[Polygon(p['vertices']) for p in j['placements']]
    s=[0]*60
    for p in P:
        a,_,b,_=p.bounds
        for i in range(max(0,int(a//100)),min(59,int(b//100))+1): s[i]+=p.intersection(box(100*i,0,100*i+100,1500)).area
    print(f[-12:-5],' '.join('%d'%(100-x/1500) for x in s), 'maxx %.0f'%max(p.bounds[2] for p in P))
