# adaptive.py OUT SEEDBASE [CAP_MINUTES=30] [X=.5] : the 40 desktop files with time given where it can still win a set.
# Every run is a normal five-minute SPaDe run that stops itself at 60 % of its time when the best block misses more than X % of the fabric for one more set (STOPAT, STOPGAP).
# A file gets a further run with a new seed while its best block so far misses less than X % for one more set, up to CAP minutes in all. The best valid layout is kept.
import sys,os,json,time,subprocess,re,shutil; R=os.path.abspath(os.path.dirname(os.path.abspath(__file__))+'/../..'); sys.path.insert(0,f'{R}/work/v4/lib'); os.chdir(R); import tmpl
out,base=sys.argv[1],int(sys.argv[2]); cap=float(sys.argv[3]) if len(sys.argv)>3 else 30; X=float(sys.argv[4]) if len(sys.argv)>4 else .5; exe=os.path.abspath(os.environ.get('EXE','work/v4/v4l.exe')); os.makedirs(out,exist_ok=True); L=f'{out}/runs.jsonl'
E=dict(os.environ,BIG='0.12,0.78,1',PAT='10',SZLO='0.02',SZHI='0.1',BIGMV='0.7',EDGE='1',SIMPL='0.0002',VAC='0.3',VACLP='1',STOPAT='0.6',STOPGAP=str(X))
a,b=open('bench/files20.txt').read().split(),open('bench/files20b.txt').read().split(); F=os.environ.get('FILES','').split() or [x for p in zip(a,b) for x in p]
old=[json.loads(l) for l in open(L)] if os.path.exists(L) else []; tot=[0,0,0]
for f in F:
    p=f'data/extracted/ITHackathon-main/train/set_{f}.json'; A=tmpl.load(p)['area']; V=[r for r in old if r['f']==f]; new=0
    room=lambda: 100*(9e4*max(r['block'] for r in V)/A/(max(r['n'] for r in V)+1)-1)
    while not V or (room()>-X and sum(r['sec'] for r in V)+292<=60*cap+20):
        o=f'{out}/{f}_{len(V)+1}.json'; t=time.time()
        c=subprocess.run([exe,p,'--mode','periodic','--time','292','--threads','8','--seed',str(base+len(V)),'--sym','--coarse','0,90,180,270','--compact','--fast','--race','--ends','--out',o],capture_output=True,text=True,env=dict(E,SAVEBLK=f'{out}/{f}_{len(V)+1}.blk')); sec=time.time()-t
        j=json.loads(c.stdout.strip().splitlines()[-1]); ok='"valid": true' in subprocess.run([sys.executable,'bench/validate.py',p,o],capture_output=True,text=True).stdout
        r=dict(f=f,run=len(V)+1,n=j['n'] if ok else 0,valid=ok,util=j['util'] if ok else 0,sec=round(sec,1),block=max(float(x) for x in re.findall(r'k\d+ ([\d.]+)%',j['log'])),log=j['log']); V.append(r); new+=1; open(L,'a').write(json.dumps(r)+'\n')
        if ok and r['n']>max([x['n'] for x in V[:-1]],default=0): shutil.copyfile(o,f'{out}/{f}_best.json')
    n=max(r['n'] for r in V); tot[0]+=100*n*A/9e6; tot[1]+=n; tot[2]+=sum(r['sec'] for r in V); k=F.index(f)+1
    print(time.strftime('%H:%M'),f,'sets by run',[r['n'] for r in V],'min %.1f'%(sum(r['sec'] for r in V)/60),'room %.2f'%room(),'| %d files: %.2f %%, %d sets, %.1f min per file'%(k,tot[0]/k,tot[1],tot[2]/60/k),flush=True)
