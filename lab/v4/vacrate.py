# how often the old hole filling accepted a hole that was never made: "widened" without a compaction before it
import json,glob,os,sys,subprocess,re
from concurrent.futures import ThreadPoolExecutor as TP
D='../../data/extracted/ITHackathon-main/train/set_%s.json'; F=sorted(re.search(r'v(\d{6})',p)[1] for p in glob.glob('sqt/v0*.json'))
E=dict(os.environ,BIG='0.12,0.78,1',PAT='10',SZLO='0.02',SZHI='0.1',BIGMV='0.7',EDGE='1',SIMPL='0.0002',VAC='0.3',VACLP='1',CMPLOG='1')
def one(a):
    f,s=a; o=subprocess.run([os.path.abspath('v4h.exe'),D%f,'--mode','ends','--blocks',f'sqt/v{f}.json','--method','pool','--margins','0.35','--time','6','--threads','1','--seed',str(s),'--out',f'sqt/o_{f}_{s}.json'],capture_output=True,text=True,env=E).stderr.splitlines()
    L=[l for l in o if 'COMPACT' in l or 'hole of type' in l]; bad=[l.strip() for i,l in enumerate(L) if 'widened' in l and 'period +0.000' in l and (i==0 or 'COMPACT' not in L[i-1])]
    return f,s,sum('hole of type' in l for l in L),bad
with TP(8) as t: Z=list(t.map(one,[(f,s) for s in (2,3,4) for f in F]))
b=[z for z in Z if z[3]]; print(len(Z),'end stages,',sum(z[2] for z in Z),'holes tried,',len(b),'end stages with a false hole:',[(z[0],z[1],len(z[3])) for z in b])
