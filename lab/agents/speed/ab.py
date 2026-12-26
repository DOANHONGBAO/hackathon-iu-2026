"""ab.py TIME CKPT NFILES SEEDS SPEC_A SPEC_B  ; SPEC = 'exe|ENV=..|flags' ; runs A and B at the same moment, 1 thread each"""
import sys,subprocess,os,re,statistics as st
os.chdir(r'D:\NCKH\HACKATHON-IU-2026')
T,CK,NF,SEEDS=sys.argv[1],sys.argv[2],sys.argv[3],[int(x) for x in sys.argv[4].split(',')]
if '-' in NF: a,b=map(int,NF.split('-')); files=open('bench/files20.txt').read().split()[a:b]
else: files=open('bench/files20.txt').read().split()[:int(NF)]
specs=sys.argv[5:7]
def start(sp,f,s):
    exe,env,fl=(sp.split('|')+['',''])[:3]
    e=dict(os.environ,CKPT=CK); e.update(x.split('=',1) for x in env.split() )
    return subprocess.Popen([os.path.abspath(f'agents/speed/{exe}'),f'data/extracted/ITHackathon-main/train/set_{f}.json','--mode','block','--k','2','--sym','--coarse','0,90,180,270','--time',T,'--threads','1','--seed',str(s),'--out',f'agents/speed/o{exe}{s}.json']+fl.split(),env=e,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True)
rows=[]
for s in SEEDS:
    for f in files:
        ps=[start(sp,f,s) for sp in specs]
        r=[]
        for p in ps:
            o,e=p.communicate()
            m=re.search(r'TRACE (.*) final (\S+)',e)
            if not m: print('ERR',f,s,o,e[-300:]); r=None; break
            r.append([tuple(map(float,x.split('/'))) for x in m[1].split()+[m[2]]])
        if r is None: continue
        rows.append(r); k=min(len(r[0]),len(r[1]))
        print(f,s,'A',' '.join(f'{a:.2f}/{b:.2f}' for a,b in r[0]),'| B',' '.join(f'{a:.2f}/{b:.2f}' for a,b in r[1]),flush=True)
n=len(CK.split(','))
for q,name in ((0,'raw'),(1,'compacted')):
    for i in range(n+1):
        i=i if i<n else -1
        d=[r[1][i][q]-r[0][i][q] for r in rows if len(r[0])==len(r[1])==n+1]
        a=[r[0][i][q] for r in rows if len(r[0])==len(r[1])==n+1]
        if len(d)<2: continue
        print(f"{name:10} at {(CK.split(',')+['final'])[i]:>6}: A {st.mean(a):.2f} B {st.mean(a)+st.mean(d):.2f} diff {st.mean(d):+.2f} se {st.stdev(d)/len(d)**.5:.2f} wins {sum(x>0 for x in d)}/{len(d)}")
