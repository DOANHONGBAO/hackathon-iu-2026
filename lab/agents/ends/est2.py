import json,re,glob
from collections import defaultdict
R=defaultdict(list)
for f in glob.glob('kaggle/real/results/spade-ideas-r*/*.jsonl'):
    for l in open(f,encoding='utf8',errors='ignore'):
        try: j=json.loads(l)
        except Exception: continue
        d=[float(x) for x in re.findall(r'k\d+ ([\d.]+)%',j.get('log','') or '')]
        if not d or not j.get('n'): continue
        nm=j['file']; g=('old' if nm.startswith('set') else 'mix')
        v=j.get('variant') or j.get('v') or j.get('tag') or ''
        R[(g,str(v))].append(((max(d)/100*j['ub']/(j['n']+1)-1)*100,100/j['ub'],j['util']*100)); R[(g,'all')].append(R[(g,str(v))][-1])
for k,a in sorted(R.items()):
    print(k,len(a),'util %.2f'%(sum(x[2] for x in a)/len(a)),{t:'%d%% of runs, +%.2f pt'%(100*sum(x[0]>=t for x in a)/len(a),sum(x[1] for x in a if x[0]>=t)/len(a)) for t in (0.4,0.6,0.8,0,-.5)})
