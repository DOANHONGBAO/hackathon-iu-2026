# poll.sh NAME : every five minutes save the results of a Colab job, until 40 files are done
cd /d/NCKH/HACKATHON-IU-2026/work/colab; N=$1; I=$(cat poll_id_$N); for r in $(seq 1 28); do sleep 300; bash call.sh run_code_cell "{\"cellId\":\"$I\"}" 60 > poll_$N.tmp; N=$N python - <<'P'
import json,time,os
N=os.environ['N']
try:
    t=json.loads(json.load(open(f'poll_{N}.tmp',encoding='utf-8'))['content'][0]); s=''.join(x for o in t['outputs'] for x in o.get('text',[]))
    L=[l for l in s.splitlines() if 'set_' in l and len(l.split())>1]
    if L: open(f'hopt_colab_{N}.txt','w').write('\n'.join(L)+'\n')
    n=len({l.split()[0] for l in L}); print(time.strftime('%H:%M'),n,'files',s.strip()[-120:].replace('\n',' '),flush=True); open(f'n_{N}','w').write(str(n))
except Exception as e: print('poll failed',repr(e)[:100],flush=True)
P
[ "$(cat n_$N 2>/dev/null)" = 40 ] && break; done; python ../v4/hd.py hopt_colab_$N.txt
