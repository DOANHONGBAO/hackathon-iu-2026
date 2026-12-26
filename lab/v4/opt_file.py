# opt_file.py OUT MINUTES SECONDS FILE.json ..: many runs per file, the best valid result is kept (for tests that are known beforehand)
#   fresh  a normal SPaDe run with a new seed
#   warm   starts from the densest different blocks of all earlier runs of this file
#   skel   starts from skeletons of the large pieces
# Every run is checked by bench/validate.py before it may replace the best one. Stop and start again at any time: OUT keeps everything.
import sys,os,json,time,subprocess,re,shutil; R=os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))); sys.path[:0]=[f'{R}/work/v4/lib/s2',f'{R}/work/v4/lib/s3']; import tmpl
out,minutes,sec,files=sys.argv[1],float(sys.argv[2]),int(sys.argv[3]),sys.argv[4:]; exe=os.path.abspath(os.environ.get('EXE',f'{R}/work/v4/v4i.exe')); TH=int(os.environ.get('TH',os.cpu_count())); T7=(-9.,-6.,-3.,0.,3.,6.,9.); T0=time.time(); H=1501.98
E=dict(os.environ,BIG='0.12,0.78,1',PAT='10',SZLO='0.02',SZHI='0.1',BIGMV='0.7',EDGE='1',SIMPL='0.0002',VAC='0.3',VACLP='1')
def pairs(F,w): # one piece of every pair that a half turn maps onto each other
    F=list(F); o=[]
    while F:
        i,a,x,y=F.pop(0); b=min(((abs((-x-u+w/2)%w-w/2)+abs(H-2*0-y-v),z) for z,(j,_,u,v) in enumerate(F) if j==i),default=(1e9,0))
        if b[0]>3: return None
        F.pop(b[1]); o.append((i,a,x,y))
    return o
class File:
    def __init__(s,p):
        s.p=p; s.G=tmpl.load(p); s.d=os.path.join(out,os.path.splitext(os.path.basename(p))[0]); os.makedirs(s.d,exist_ok=True); s.log=f'{s.d}/runs.jsonl'; s.runs=[json.loads(l) for l in open(s.log)] if os.path.exists(s.log) else []; s.pool=json.load(open(f'{s.d}/blocks.json')) if os.path.exists(f'{s.d}/blocks.json') else []
    n=property(lambda s:max((r['n'] for r in s.runs if r.get('valid')),default=0))
    dens=lambda s,b:100*b['k']*s.G['area']/b['w']/1500
    def gap(s): # block density still missing for one more set (with .3 % of fabric to spare for the two ends)
        return 100*(s.n+1)*s.G['area']*1.003/9e6-(s.dens(s.pool[0]) if s.pool else 0)
    def run(s,mode):
        i=len(s.runs)+1; r=dict(i=i,mode=mode,sec=sec); t=time.time(); o,b,l=(f'{s.d}/_{x}.json' for x in 'obl'); e=dict(E,SAVEBLK=b)
        for x in (o,b): 
            if os.path.exists(x): os.remove(x)
        L=[]
        if mode=='warm': L=[dict(k=z['k'],w=z['w'],pls=q) for z in s.pool[:10] if (q:=pairs(z['pls'],z['w']))]
        if mode=='skel': import skel; L=[dict(k=z['k'],w=z['w'],pls=z['pls']) for z in skel.starts(s.p,20,i,chains=3,top=16,tilts=T7,par=TH)[0]]
        if L: json.dump(L,open(l,'w')); e['LIB']=l; r['lib']=len(L)
        c=subprocess.run([exe,s.p,'--mode','periodic','--time',str(int(sec-(time.time()-t))),'--threads',str(TH),'--seed',str(1000+i),'--sym','--coarse','0,90,180,270','--compact','--fast','--race','--ends','--out',o],capture_output=True,text=True,env=e)
        try:
            j=json.loads(c.stdout.strip().splitlines()[-1]); v=json.loads(re.search(r'\{.*\}',subprocess.run([sys.executable,f'{R}/bench/validate.py',s.p,o],capture_output=True,text=True).stdout,re.S)[0]); r.update(n=j['n'],util=j['util'],valid=v.get('valid') is True,start=(re.findall(r'best starts \[([^\]]*)\]',j['log']) or [''])[-1])
        except Exception as x: r.update(n=0,util=0,valid=False,error=repr(x)[:200])
        old=s.n
        if r['valid'] and r['n']>old: shutil.copyfile(o,f'{s.d}/best.json')
        if os.path.exists(b):
            r['dens']=round(s.dens(json.load(open(b))[0]),3)
            for z in json.load(open(b))[:4]:
                if all(abs(z['w']/z['k']-q['w']/q['k'])>.05 for q in s.pool): s.pool.append(z)
            s.pool=sorted(s.pool,key=lambda z:z['w']/z['k'])[:40]; json.dump(s.pool,open(f'{s.d}/blocks.json','w'))
        s.runs.append(r); open(s.log,'a').write(json.dumps(r)+'\n'); print(time.strftime('%H:%M'),os.path.basename(s.p),i,mode,'n',r['n'],'block',r.get('dens'),'valid',r['valid'],'| best n',s.n,'%.2f %%'%(100*s.n*s.G['area']/9e6),'missing density %.2f'%s.gap(),r.get('error',''),flush=True)
F=[File(p) for p in files]; MODES=('fresh','fresh','warm','skel','fresh','warm')
while time.time()-T0<60*minutes-sec*.5:
    m=min(len(f.runs) for f in F)
    # three rounds for every file, then the files that miss the least density for their next set, three runs at most ahead of the others
    f=min(F,key=lambda f:len(f.runs)) if m<3 else min((f for f in F if len(f.runs)<=m+3),key=lambda f:f.gap()+.25*(len(f.runs)-m)); f.run(MODES[len(f.runs)%len(MODES)])
print('mean of the best results: %.2f %%'%(sum(100*f.n*f.G['area']/9e6 for f in F)/len(F)),[(os.path.basename(f.p),f.n,len(f.runs)) for f in F])
