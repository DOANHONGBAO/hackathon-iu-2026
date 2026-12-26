# hopping from dense blocks near their next set, with and without the charge for a bad cut: what happens to the density and to the cut loss
import json,sys,os,subprocess,numpy as np; sys.argv=[sys.argv[0]]+sys.argv[1:]; src=open('work/v4/easycut.py').read().split('X=[]')[0]; exec(src)
from concurrent.futures import ThreadPoolExecutor as T
B={}
for f,n,b in R:
    per=b['w']/b['k']; m=int(6000/per*.993)+1; near=1-m*per/6000
    if -.008<near<.007 and (f not in B or abs(near)<abs(B[f][2])): B[f]=(b,m,near)
F=sorted(B); print(len(F),'files'); sec=sys.argv[1]; seed=sys.argv[2]; ARMS=[('no','0'),('.1','.1'),('.2','.2')]
E=dict(os.environ,PAT='10',SZLO='0.02',SZHI='0.1',BIGMV='0.7',EDGE='1',SIMPL='0.0002'); exe=os.path.abspath('work/v4/v4k.exe')
def low(b): return dict(b,pls=[[*q[:-1],q[-1]-1.0] if len(q)==4 else [q[0],[q[1][0],[q[1][1][0],q[1][1][1]-1.0]]] for q in b['pls']])
for f in F: json.dump([low(B[f][0])],open(f'work/v4/cutt/{f}.json','w'))
def job(t):
    f,(a,w)=t; o=f'work/v4/cutt/{f}_{a}_{seed}.json'
    c=subprocess.run([exe,D%f,'--mode','bench','--blocks',f'work/v4/cutt/{f}.json','--nb','1','--secs',sec,'--threads','1','--seed',seed,'--save',o],capture_output=True,text=True,env=dict(E,CUTW=w))
    if not os.path.exists(o): return f,a,None,c.stderr[-300:]
    b=json.load(open(o))[0]; m=B[f][1]; per=b['w']/b['k']; return f,a,(1-m*per/6000)*100,cut(f,b,m)-m*per
with T(8) as p: V={(f,a):(x,y) for f,a,x,y in p.map(job,[(f,a) for f in F for a in ARMS])}
for f in F: b,m,near=B[f]; print(f,m,'start spare %.2f loss %.0f |'%(near*100,cut(f,b,m)-m*b['w']/b['k']),' | '.join('%s %.2f %.0f'%(a,*V[f,a]) if V[f,a][0] is not None else V[f,a][1] for a,_ in ARMS))
for a,_ in ARMS: print(a,'spare %.3f%% loss %.0f mm'%tuple(np.mean([V[f,a] for f in F],0)))
