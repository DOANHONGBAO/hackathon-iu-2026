# thr_loop.py SECONDS SEEDS FILES..: block density after the same total time, skeletons once ("one") against skeletons -> SPaDe -> improve the skeletons of its best blocks -> SPaDe ("loop")
import sys,os,json,time,subprocess,importlib.util
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0,'work/v4/lib/s2'); import skel,tmpl
sp=importlib.util.spec_from_file_location('again','work/v4/lib/s3/again.py'); again=importlib.util.module_from_spec(sp); sp.loader.exec_module(again)
sec=float(sys.argv[1]); seeds=[int(x) for x in sys.argv[2].split(',')]; files=sys.argv[3:]; O='work/v4/thr_loop.jsonl'; T7=(-9.,-6.,-3.,0.,3.,6.,9.)
E=dict(os.environ,BIG='0.12,0.78,1',PAT='10',SZLO='0.02',SZHI='0.1',BIGMV='0.7',EDGE='1',SIMPL='0.0002',VAC='0.3',VACLP='1')
def spade(p,L,t,s):
    json.dump([dict(k=z['k'],w=z['w'],pls=z['pls']) for z in L],open('work/v4/_3l.json','w'))
    if os.path.exists('work/v4/_3s.json'): os.remove('work/v4/_3s.json')
    subprocess.run([os.path.abspath('work/v4/v4lib.exe'),p,'--mode','periodic','--time',str(max(5,int(t))),'--threads','8','--seed',str(s),'--sym','--coarse','0,90,180,270','--compact','--fast','--race','--ends','--out','work/v4/_3o.json'],capture_output=True,text=True,env=dict(E,LIB='work/v4/_3l.json',ONLYBLK='work/v4/_3s.json')); return json.load(open('work/v4/_3s.json'))
for s in seeds:
    for q,f in enumerate(files):
        p=f'data/extracted/ITHackathon-main/train/set_{f}.json'; G=tmpl.load(p); d=lambda b:100*b['k']*G['area']/b['w']/1500
        for a in (('one','loop') if (s+q)%2 else ('loop','one')):
            t=time.time(); L,x=skel.starts(p,12,s,chains=3,top=14,tilts=T7,par=8); r=dict(file=f,seed=s,arm=a,time=sec)
            if a=='one': B=spade(p,L,sec-(time.time()-t),s); r['dens']=d(B[0])
            else:
                left=sec-(time.time()-t); B=spade(p,L,left*.5,s); r['first']=d(B[0]); two=[b for b in B if b['k']==2][:4]; u=time.time()
                with ThreadPoolExecutor(4) as pool: S=list(pool.map(lambda b:again.improve(p,b,4,s,chains=3,par=2),two))
                r['walk']=[z if isinstance(z,str) else [round(z['w0'],1),round(z['start'],1),round(float(z['w'].min()),1)] for z in S]; M=[again.to_lib(p,z,2,top=4,seed=s) for z in S if not isinstance(z,str)]; M=[m[i] for i in range(4) for m in M if i<len(m)]; r['improve_s']=round(time.time()-u,1); r['lib']=len(M)
                C=spade(p,M,sec-(time.time()-t),s+50) if M else B; r['second']=d(C[0]); r['dens']=max(r['first'],r['second'])
            r['took']=round(time.time()-t,1); open(O,'a').write(json.dumps(r)+'\n'); print(f,s,a,'%.2f'%r['dens'],{k:v for k,v in r.items() if k in('first','second','walk','improve_s','lib','took')},time.strftime('%H:%M'),flush=True)
