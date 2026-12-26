"""multi.py OUT TIME CKPT FILES(a-b) SEEDS [name=]SPEC... : all specs on the same files/seeds, two jobs at a time, file by file"""
import sys,subprocess,os,re,json,statistics as st
from concurrent.futures import ThreadPoolExecutor
os.chdir(r'D:\NCKH\HACKATHON-IU-2026')
OUT,T,CK=sys.argv[1:4]; a,b=map(int,sys.argv[4].split('-')); files=open('bench/files20.txt').read().split()[a:b]
SEEDS=[int(x) for x in sys.argv[5].split(',')]; specs=[s.split('=',1) for s in sys.argv[6:]]
def run(sp,f,s):
    name,sp=sp; exe,env,fl=(sp.split('|')+['',''])[:3]
    e=dict(os.environ,CKPT=CK); e.update(x.split('=',1) for x in env.split())
    p=subprocess.run([os.path.abspath(f'agents/speed/{exe}'),f'data/extracted/ITHackathon-main/train/set_{f}.json','--mode','block','--k','2','--sym','--coarse','0,90,180,270','--time',T,'--threads','1','--seed',str(s),'--out',f'agents/speed/om{name}.json']+fl.split(),env=e,capture_output=True,text=True)
    m=re.search(r'TRACE (.*) final (\S+)',p.stderr)
    return (name,f,s,[tuple(map(float,x.split('/'))) for x in m[1].split()+[m[2]]] if m else None)
R={}
with ThreadPoolExecutor(2) as ex, open('agents/speed/'+OUT,'a') as o:
    for r in ex.map(lambda t: run(*t),[(sp,f,s) for s in SEEDS for f in files for sp in specs]):
        o.write(json.dumps(r)+'\n'); o.flush(); R[r[0],r[1],r[2]]=r[3]
        if r[3] is None: print('ERR',r)
if CK=='99': CK=''; n=1
else: n=len(CK.split(','))+1
base=specs[0][0]
for i in range(n-1,-1,-1):
    for name,_ in specs:
        ks=[k[1:] for k in R if k[0]==name and all(R.get((x[0],)+k[1:]) and len(R[(x[0],)+k[1:]])==n for x in specs)]
        s=''
        for q in (0,1):
            v=[R[(name,)+k][i][q] for k in ks]; d=[R[(name,)+k][i][q]-R[(base,)+k][i][q] for k in ks]
            s+=f"  {('raw','cmp')[q]} {st.mean(v):.2f} diff {st.mean(d):+.2f} se {st.stdev(d)/len(d)**.5:.2f} wins {sum(x>0 for x in d)}/{len(d)} |"
        print(f"t={([x for x in CK.split(',') if x]+['final'])[i]:>5} {name:10}{s}")
