# joins the hard files (time rule, hard_BASE) with the other files (five-minute runs t8all_1 / t8all_2, whose set counts never changed in 5-6 runs)
import json,re,glob,statistics as S
rd=lambda p:{l.split()[0]:(int(re.search(r'"n":(\d+)',l)[1]),100*float(re.search(r'"util":([\d.]+)',l)[1])) for l in open(p) if '"n"' in l}
A=[rd(f'work/v4/t8all_{s}.txt') for s in (1,2)]; tot=[]
for p in sorted(glob.glob('work/v4/hard_*/runs.jsonl')):
    H={}
    for l in open(p): r=json.loads(l); H.setdefault(r['f'],[]).append(r)
    o=[]
    for a in A:
        rest=[a[f] for f in a if f not in H]; o.append((sum(x[0] for x in rest)+sum(max(r['n'] for r in v) for v in H.values()),(sum(x[1] for x in rest)+sum(100*max(r['util'] for r in v) for v in H.values()))/len(a)))
    print(p.split('/')[-2] if '/' in p else p,len(H),'hard files, valid runs',sum(r['valid'] for v in H.values() for r in v),'of',sum(map(len,H.values())),'minutes per hard file %.1f'%(sum(r['sec'] for v in H.values() for r in v)/60/len(H)),'| joined with the others:',' / '.join(f'{n} sets {u:.2f} %' for n,u in o),'(before 880 86.35 / 880 86.39)')
    print('   ',', '.join(f"{f} {'/'.join(str(a[f][0]) for a in A)}->{max(r['n'] for r in v)}" for f,v in H.items()))
import os,subprocess
if os.path.exists('work/v4/build.flag') and os.environ.get('FILES'): print(subprocess.run(['bash','work/v4/between.sh'],capture_output=True,text=True).stdout,flush=True)
