import json,glob,collections as C,statistics as S
W=C.defaultdict(list)
for p in glob.glob('kaggle/real/results/spade-ideas-r31-*/results_*.jsonl'):
    for l in open(p):
        r=json.loads(l)
        if r.get('blocks'): W[r['file'][4:10],r['type'],r['sign']].append((min(w/k for k,w in r['blocks']),r['area'],r['seed']))
D=[]
for f in sorted({k[0] for k in W}):
    e=[a/w/15 for w,a,_ in W[f,-1,0]]; o=[]
    for t in sorted({k[1] for k in W if k[0]==f and k[1]>=0}):
        m={s:w for w,a,s in W[f,t,-1]}; ar={s:a for w,a,s in W[f,t,-1]}; o+=[(t,(a+ar[s])/(w+m[s])/15) for w,a,s in W[f,t,1] if s in m]
    x=[v for _,v in o]; D.append(S.mean(x)-S.mean(e)); se=(S.variance(x)/len(x)+S.variance(e)/len(e))**.5
    print(f,'exact %.2f best %.2f (n %d) | mixed %.2f best %.2f (n %d) | diff %+.2f +- %.2f'%(S.mean(e),max(e),len(e),S.mean(x),max(x),len(x),D[-1],se),'by type',{t:round(S.mean([v for u,v in o if u==t]),2) for t in {u for u,_ in o}},
      '| best more + best fewer',{t:round((min(W[f,t,1])[1]+min(W[f,t,-1])[1])/(min(W[f,t,1])[0]+min(W[f,t,-1])[0])/15,2) for t in {u for u,_ in o}})
print('mean diff %+.2f +- %.2f'%(S.mean(D),S.stdev(D)/len(D)**.5))
