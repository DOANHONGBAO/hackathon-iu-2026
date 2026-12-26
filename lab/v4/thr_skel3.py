# thr_skel.py SECONDS ARMS SEEDS FILES..: SPaDe with and without skeleton starts on the files whose number of sets changes from run to run
import sys,os,json,time,subprocess,re; sys.path.insert(0,'work/v4/lib/s2'); import skel,tmpl,importlib.util
sp=importlib.util.spec_from_file_location('skel5',os.path.abspath('work/v4/lib/s5/skel.py')); skel5=importlib.util.module_from_spec(sp); sp.loader.exec_module(skel5)
sec=int(sys.argv[1]); arms=sys.argv[2].split(','); seeds=[int(x) for x in sys.argv[3].split(',')]; files=sys.argv[4:]; O='work/v4/thr_skel.jsonl'; T7=(-9.,-6.,-3.,0.,3.,6.,9.)
E=dict(os.environ,BIG='0.12,0.78,1',PAT='10',SZLO='0.02',SZHI='0.1',BIGMV='0.7',EDGE='1',SIMPL='0.0002',VAC='0.3',VACLP='1'); have={(r['file'],r['seed'],r['arm'],r['time']) for r in map(json.loads,open(O))} if os.path.exists(O) else set()
for s in seeds:
    for q,f in enumerate(files):
        for a in (arms if (s+q)%2 else arms[::-1]):
            if (f,s,a,sec) in have: continue
            p=f'data/extracted/ITHackathon-main/train/set_{f}.json'; G=tmpl.load(p); r=dict(file=f,seed=s,arm=a,time=sec); t=time.time(); e=dict(E,SAVEBLK='work/v4/_2s.json')
            if a!='no':
                sk=skel5 if a.startswith('fine') else skel; de=float('.'+(a[4:] or '78')); e['BIG']=f'0.12,{de},1'
                big=9e6/G['area']>=30; L,x=sk.starts(p,10 if big else 20,s,chains=3,top=8 if big else 16,tilts=T7,par=8,dens=de); x=[x]
                if big: M,y=sk.starts(p,10,s,chains=3,top=8,tilts=T7,par=8,dens=de,k=4); L=[z for w in zip(L,M) for z in w]+L[len(M):]+M[len(L):]; x.append(y)
                json.dump([dict(k=z['k'],w=z['w'],pls=z['pls']) for z in L],open('work/v4/_2l.json','w')); e['LIB']='work/v4/_2l.json'; r.update(skel=x,prep=round(time.time()-t,1),lib=len(L))
            c=subprocess.run([os.path.abspath('work/v4/v4lib.exe'),p,'--mode','periodic','--time',str(int(sec-(time.time()-t))),'--threads','8','--seed',str(s),'--sym','--coarse','0,90,180,270','--compact','--fast','--race','--ends','--out','work/v4/_2o.json'],capture_output=True,text=True,env=e)
            j=json.loads(c.stdout.strip().splitlines()[-1]); b=json.load(open('work/v4/_2s.json')) if os.path.exists('work/v4/_2s.json') else [dict(k=int(x),w=int(x)*G['area']/float(y)/15,pls=[]) for x,y in re.findall(r'k(\d+) ([\d.]+)%',j['log'])]; b.sort(key=lambda z:z['w']/z['k']); os.path.exists('work/v4/_2s.json') and os.remove('work/v4/_2s.json'); r.update(n=j['n'],util=j['util'],log=j['log'],dens=[(z['k'],round(z['k']*G['area']/z['w']/1500,5)) for z in b][:5],best=b[:1]); r['valid']='"valid": true' in subprocess.run([sys.executable,'bench/validate.py',p,'work/v4/_2o.json'],capture_output=True,text=True).stdout
            open(O,'a').write(json.dumps(r)+'\n'); print(f,s,a,'n',r['n'],'block %.2f'%(100*r['dens'][0][1] if r['dens'] else 0),'prep',r.get('prep'),r['valid'],re.findall(r'best starts \[[^\]]*\]',r['log'])[-1:],time.strftime('%H:%M'),flush=True)
