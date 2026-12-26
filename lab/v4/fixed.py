# where the hopping time goes: every try starts from the same finished block (FIXED), 16 blocks
import subprocess,os,json,collections; from concurrent.futures import ThreadPoolExecutor as T
E=dict(os.environ,PAT='10',SZLO='0.02',SZHI='0.1',BIGMV='0.7',EDGE='1',SIMPL='0.0002',FIXED='1'); F='000924 000113 000257 000588 000577 000438 000526 000586'.split(); X=os.path.abspath('work/v4/v4j.exe')
def job(f): return [(f,)+tuple(map(float,l.split()[1:])) for l in subprocess.run([X,f'data/extracted/ITHackathon-main/train/set_{f}.json','--mode','bench','--blocks',f'work/v4/blk2/set_{f}.json','--nb','2','--secs','50','--threads','2','--seed','5'],capture_output=True,text=True,env=E).stdout.splitlines() if l.startswith('T ')]
with T(4) as p: R=[r for v in p.map(job,F) for r in v]
json.dump(R,open('work/v4/fixed.json','w')); print(len(R))
