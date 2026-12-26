# end stage on saved blocks, before and after the repair of the hole filling: how many runs end with sheets that hold overlapping pieces
import json,glob,os,sys,subprocess,re,numpy as np
from concurrent.futures import ThreadPoolExecutor as TP
from shapely.geometry import Polygon; from shapely import affinity; from shapely.strtree import STRtree
D='../../data/extracted/ITHackathon-main/train/set_%s.json'; sec,seeds=float(sys.argv[1]),[int(x) for x in sys.argv[2].split(',')]; R={}
for p in glob.glob('../../kaggle/real/results/spade-ideas-r3[67]-*/*.jsonl')+['thr_skel.jsonl','thr_hop.jsonl']:
    for l in open(p):
        r=json.loads(l); f=re.search(r'\d{6}',r['file'])[0]
        if r.get('best') and (f not in R or r['best'][0]['w']/r['best'][0]['k']<R[f]['w']/R[f]['k']): R[f]=r['best'][0]
F=sorted(R); print(len(F),'files'); os.makedirs('sqt',exist_ok=True)
for f in F: b=dict(R[f]); b['pls']=[[t,r,x,y-1.0] for t,r,x,y in b['pls']]; json.dump([b],open(f'sqt/v{f}.json','w'))
E=dict(os.environ,BIG='0.12,0.78,1',PAT='10',SZLO='0.02',SZHI='0.1',BIGMV='0.7',EDGE='1',SIMPL='0.0002',VAC='0.3',VACLP='1',CMPLOG='1')
def over(f,p):
    S=[]
    for x in json.load(open(D%f))['pieces']: g=Polygon(x['vertices']); c=g.centroid; S.append(affinity.translate(g,-c.x,-c.y))
    s=json.load(open(p))['sheets'][0]; G=[affinity.translate(affinity.rotate(S[t],r,origin=(0,0),use_radians=True),x,y) for t,r,x,y in s['pls']]; T=STRtree(G)
    return round(s['over'],1),sum(g.intersection(G[j]).area>1 for i,g in enumerate(G) for j in T.query(g) if j>i)
def one(a):
    f,s,x=a; q=os.path.abspath(f'sqt/q_{f}_{s}_{x}.json'); 
    if os.path.exists(q): os.remove(q)
    c=subprocess.run([os.path.abspath(f'v4{x}.exe'),D%f,'--mode','ends','--blocks',f'sqt/v{f}.json','--method','pool','--margins','0.35','--time',str(sec),'--threads','1','--seed',str(s),'--out',f'sqt/o_{f}_{s}_{x}.json'],capture_output=True,text=True,env=dict(E,SQDUMP=q)); o=c.stderr+c.stdout
    return f,s,x,'"ok":true' in o,(over(f,q) if os.path.exists(q) else None),len(re.findall('NOT VALID',o)),len(re.findall('refused',o)),re.findall(r'holes of k\d+ [^:]*: (.*)',o)[:1]
J=[(f,s,x) for f in F for s in seeds for x in ('h','i')]
with TP(8) as t: Z=list(t.map(one,J))
for x,n in (('h','before'),('i','after')):
    z=[r for r in Z if r[2]==x]; d=[r for r in z if r[4]]; print(n,len(z),'runs, sheets recorded in',len(d),', with overlaps',sum(r[4][1]>0 for r in d),', won',sum(r[3] for r in z),', squeezes thrown away as not valid',sum(r[5] for r in z),', refused holes',sum(r[6] for r in z),', files hit',sorted({r[0] for r in d if r[4][1]>0}))
json.dump(Z,open('sqt/vactest.json','w'))
