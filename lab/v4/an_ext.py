# r48: what the extra end time (EXT) wins on top of the same run
import json,glob,re,collections
X=[json.loads(l) for p in glob.glob('kaggle/real/results/spade-ideas-r48-*/*.jsonl') for l in open(p)]
print(len(X),'runs, invalid',sum(not x.get('valid') for x in X),[x['error'] for x in X if 'error' in x][:3]); T=collections.defaultdict(lambda:[0,0])
for x in sorted(X,key=lambda x:x['file']):
    t=x.get('log',''); e=[float(s) for s in re.findall(r'longer ends n=\d+ spare (-?[\d.]+)%',t)]
    if not e: continue
    w=t.count('(longer ends)'); mm=re.findall(r'(\d+) mm too long',t.split('longer ends')[-1]); s=e[0]; b='<0' if s<0 else '0-.2' if s<.2 else '.2-.5' if s<.5 else '>.5'
    T[b][0]+=1; T[b][1]+=w>0; print(x['file'][4:10],x['seed'],'sets',x['n']-w,'->',x['n'],'spare %.2f'%s,mm[-1:],'sec',x.get('sec'))
print('won by spare:',{k:'%d of %d'%(v[1],v[0]) for k,v in T.items()})
