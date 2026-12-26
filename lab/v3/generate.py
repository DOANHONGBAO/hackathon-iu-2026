from pathlib import Path
import random, json, zipfile, hashlib, math, collections
from shapely.geometry import Polygon
D=Path(__file__).resolve().parent
rng=random.Random(20261218)
z=zipfile.ZipFile(D.parent/'data/ITHackathon-main.zip')
ids=rng.sample(sorted(set(range(1000))-{4,10,20,30,40,50,60,70}),300)
def load(i):
    return json.loads(z.read(f'ITHackathon-main/train/set_{i:06d}.json'))
def area(p):return sum(Polygon(x['vertices']).area*x['quantity'] for x in p)
def synth(i):
    # Use only type counts, quantities and approximate piece areas from held-out templates.
    pieces=load(i)['pieces']
    for p in pieces:
        target=Polygon(p['vertices']).area*rng.uniform(.88,1.12)
        n=len(p['vertices'])
        ratio=rng.uniform(1.,3.2)
        if n<=5:
            v=[(0,0),(1,0),(rng.uniform(.62,1.15),1),(rng.uniform(0,.3),1)]
        elif rng.random()<.18:
            t=rng.uniform(.18,.42)
            v=[(0,0),(1,0),(1,1),(1-t,1),(1-t,t),(t,t),(t,1),(0,1)]
        else:
            ph=[rng.uniform(0,math.tau) for _ in range(4)]
            v=[]
            for j in range(n):
                a=math.tau*j/n
                r=1+sum(.22/(1+k)*math.cos((k+2)*a+q) for k,q in enumerate(ph))
                v.append((r*math.cos(a),r*math.sin(a)))
        scale=math.sqrt(target/(Polygon(v).area*ratio))
        x0,y0,_,_=Polygon(v).bounds
        v=[[round((x-x0)*scale*ratio,3),round((y-y0)*scale,3)] for x,y in v]
        shape=Polygon(v)
        assert shape.is_valid and shape.exterior.is_ccw and max(shape.bounds)<1450
        p['vertices']=v
    return dict(L=6000,W=1500,pieces=pieces)
data=D/'cases'; data.mkdir(exist_ok=True)
records=[]
for k,i in enumerate(ids):
    custom=k>=200
    obj=synth(i) if custom else load(i)
    name=f'syn_{k-200:03d}.json' if custom else f'set_{i:06d}.json'
    (data/name).write_text(json.dumps(obj,separators=(',',':')))
    shard=k%6
    records.append(dict(file=name,group='synthetic' if custom else 'train',template=i,shard=shard,account=1+shard//2,sha256=hashlib.sha256((data/name).read_bytes()).hexdigest()))
rng.shuffle(records)
for sh in range(6):
    batch=[r for r in records if r['shard']==sh]
    assert len(batch)==50
    for k,r in enumerate(batch): r['first']='v3' if k%2 else 'v2'
assert len(set(r['sha256'] for r in records))==300
(D/'manifest.json').write_text(json.dumps(records,indent=2))
print(collections.Counter((r['account'],r['shard'],r['group']) for r in records))
