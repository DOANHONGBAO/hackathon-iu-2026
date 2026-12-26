import json,sys,re,numpy as np,tmpl
from shapely.geometry import Polygon
from shapely import affinity
D='../../../data/extracted/ITHackathon-main/train/'; H=1501.98
for l in open('../../../kaggle/real/results/spade-ideas-r32-2/library_2.jsonl').read().splitlines()[:3]:
    r=json.loads(l); I=json.load(open(D+f"set_{r['file']}.json")); G=tmpl.load(D+f"set_{r['file']}.json"); rng=np.random.default_rng(1)
    for e in (0,.02,.05,.12):
        J=json.loads(json.dumps(I))
        for p in J['pieces']:
            v=np.array(p['vertices'],float); a=tmpl.piece(v)['phi']; R=np.array([[np.cos(a),np.sin(a)],[-np.sin(a),np.cos(a)]]); p['vertices']=((v@R.T*np.exp(e*rng.standard_normal(2)))@R).tolist()
        json.dump(J,open('_v.json','w')); F=tmpl.load('_v.json'); v=tmpl.match(F,G)[0]; b=r['blocks'][0]; d=b['k']*G['area']/b['w']/1500
        for q in (d*(1-v/2)-.004,.78):
            s,lost=tmpl.carry(F,G,b,H,rng,q); w=s['w']; P=[]
            for i,t,x,y in s['pls']:
                c=np.array(J['pieces'][i]['vertices'],float); c-=F['P'][i]['c']; m=np.array([[np.cos(t),-np.sin(t)],[np.sin(t),np.cos(t)]]); c=c@m.T
                for g in (c+[x,y],-c+[w-x,H-y]): P.append(Polygon(g).buffer(0))
            A=0
            for i,a in enumerate(P):
                for j,bb in enumerate(P):
                    for z in (-w,0,w):
                        if (j>i) or (j==i and z>0): A+=a.intersection(affinity.translate(bb,z,0)).area
            print(r['file'],'eps',e,'mismatch %.3f'%v,'density solved %.4f start %.3f'%(d,q),'lost',lost,'overlap share %.4f'%(A/(b['k']*F['area'])))
