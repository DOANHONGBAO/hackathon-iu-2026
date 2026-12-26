# thr_hop.py SECONDS ARMS SEEDS FILES..: when to begin moving pieces inside the blocks (HOPAT) and on how many blocks per thread at first (HOPM), on the files whose number of sets changes from run to run
import sys,os,json,time,subprocess,re; sys.path.insert(0,'work/v4/lib'); import tmpl
SET=dict(no={},h12=dict(HOPAT='0.12'),h12w=dict(HOPAT='0.12',HOPM='5'),late=dict(SP1='0.5',TEND='0.15'),cut=dict(CUTW='0.1'),cutlate=dict(CUTW='0.1',SP1='0.5',TEND='0.15'),cut2=dict(CUTW='0.2')) # late: the ends get an early turn only with plenty of room, and a shorter last one
sec=int(sys.argv[1]); arms=sys.argv[2].split(','); seeds=[int(x) for x in sys.argv[3].split(',')]; files=sys.argv[4:]; O=os.environ.get('OUT','work/v4/thr_hop.jsonl')
E=dict(os.environ,BIG='0.12,0.78,1',PAT='10',SZLO='0.02',SZHI='0.1',BIGMV='0.7',EDGE='1',SIMPL='0.0002',VAC='0.3',VACLP='1'); have={(r['file'],r['seed'],r['arm'],r['time']) for r in map(json.loads,open(O))} if os.path.exists(O) else set()
for s in seeds:
    for q,f in enumerate(files):
        for a in arms[q%len(arms):]+arms[:q%len(arms)]:
            if (f,s,a,sec) in have: continue
            p=f'data/extracted/ITHackathon-main/train/set_{f}.json'; G=tmpl.load(p); r=dict(file=f,seed=s,arm=a,time=sec); e=dict(E,SAVEBLK='work/v4/_hs.json',SQDUMP=f"work/v4/{os.environ.get('SQ','sq')}/{f}_{s}_{a}_{sec}.json",**SET[a])
            c=subprocess.run([os.path.abspath(os.environ.get('EXE','work/v4/v4h.exe')),p,'--mode','periodic','--time',str(sec),'--threads','8','--seed',str(s),'--sym','--coarse','0,90,180,270','--compact','--fast','--race','--ends','--out','work/v4/_ho.json'],capture_output=True,text=True,env=e)
            j=json.loads(c.stdout.strip().splitlines()[-1]); b=json.load(open('work/v4/_hs.json')); os.remove('work/v4/_hs.json'); r.update(n=j['n'],util=j['util'],log=j['log'],dens=[(z['k'],round(z['k']*G['area']/z['w']/1500,5)) for z in b][:5],best=b[:1]); r['valid']='"valid": true' in subprocess.run([sys.executable,'bench/validate.py',p,'work/v4/_ho.json'],capture_output=True,text=True).stdout
            open(O,'a').write(json.dumps(r)+'\n'); print(f,s,a,'n',r['n'],'block %.2f'%(100*r['dens'][0][1] if r['dens'] else 0),r['valid'],re.findall(r'\(starts [^)]*\)',r['log'])[-1:],time.strftime('%H:%M'),flush=True)
