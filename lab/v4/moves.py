# moves.py SECONDS SEED ARMS : hopping from 16 finished blocks, one thread each; the arms share blocks and seeds. Table: gain in block density against the first arm
import sys,os,subprocess,json,statistics as S; from concurrent.futures import ThreadPoolExecutor as T
A=dict(no={},learn=dict(LEARN='1'),cut1=dict(CUTW='.1'),cut2=dict(CUTW='.2'),x4=dict(XBEST='4'),x12=dict(XBEST='12'),x40=dict(XBEST='40'),twist=dict(TWIST='.15'),chain=dict(KICK='.01',CHAIN='5'),both=dict(TWIST='.15',KICK='.01',CHAIN='5'),twist30=dict(TWIST='.3'),chain3=dict(KICK='.006',CHAIN='3'),chain10=dict(KICK='.01',CHAIN='10'),chain20=dict(KICK='.02',CHAIN='10'))
E=dict(os.environ,PAT='10',SZLO='0.02',SZHI='0.1',BIGMV='0.7',EDGE='1',SIMPL='0.0002',CMPLOG='1'); sec,seed,arms=sys.argv[1],sys.argv[2],sys.argv[3].split(','); F='000924 000113 000257 000588 000577 000438 000526 000586'.split(); X=os.path.abspath(os.environ.get('EXE','work/v4/v4j.exe'))
def job(t):
    f,a=t; c=subprocess.run([X,f'data/extracted/ITHackathon-main/train/set_{f}.json','--mode','bench','--blocks',f'work/v4/blk2/set_{f}.json','--nb','2','--secs',sec,'--threads','2','--seed',seed],capture_output=True,text=True,env=dict(E,**A[a]))
    r=[l.split() for l in c.stdout.splitlines() if l.startswith('BENCH')]; h=[l for l in c.stderr.splitlines() if l.startswith('HOP')]
    return f,a,[(float(x[3]),float(x[4])) for x in r],h or [c.stderr[-300:]]
R={}
with T(4) as p:
    for f,a,v,h in p.map(job,[(f,a) for f in F for a in arms]):
        for j,x in enumerate(v): R[f,j,a]=x
        open('work/v4/moves.log','a').write(''.join(f'{sec} {seed} {f} {a} {l}\n' for l in h)); json.dump(dict(sec=sec,seed=seed,f=f,a=a,v=v),open('work/v4/moves.jsonl','a')); open('work/v4/moves.jsonl','a').write('\n')
K=sorted({k[:2] for k in R}); print(len(K),'blocks, start %.2f'%S.mean(R[k+(arms[0],)][0] for k in K))
for a in arms: d=[R[k+(a,)][1]-R[k+(arms[0],)][1] for k in K]; print('%-8s gain %+.3f  against %s %+.3f +- %.3f  better/worse %d/%d'%(a,S.mean(R[k+(a,)][1]-R[k+(a,)][0] for k in K),arms[0],S.mean(d),S.stdev(d)/len(d)**.5,sum(x>.005 for x in d),sum(x<-.005 for x in d)))
