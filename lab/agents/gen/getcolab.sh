# getcolab.sh NAME : fetch the results of a Colab job into agents/gen/colab_NAME.txt
cd /d/NCKH/HACKATHON-IU-2026/work/colab; bash call.sh run_code_cell "{\"cellId\":\"$(cat poll_id_$1)\"}" 60 > ../../agents/gen/tmp_$1.json; cd ../../agents/gen; N=$1 python - <<'P'
import json,os
N=os.environ['N']; t=json.loads(json.load(open(f'tmp_{N}.json',encoding='utf-8'))['content'][0]); s=''.join(x for o in t['outputs'] for x in o.get('text',[]))
L=[l for l in s.splitlines() if l.startswith('set_')]; open(f'colab_{N}.txt','w').write('\n'.join(L)+'\n'); print(len(L),'lines',len({l.split()[0] for l in L}),'files |',s.strip()[-150:].replace('\n',' '))
P
