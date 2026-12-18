import json,sys,collections
R=collections.defaultdict(dict)
for l in open(sys.argv[1]):
    r=json.loads(l); R[r['file']][r['mode']]=r
modes=['cold','warm','multi','lns','rko','rkosep','periodic']
print('file','ub',*modes)
full=[f for f in R if all(m in R[f] for m in modes)]
for f in R: print(f.removeprefix("set_").removesuffix(".json"),'%.2f'%R[f][next(iter(R[f]))]['ub'],*[R[f][m]['check']['n'] if m in R[f] else '-' for m in modes])
print('complete files',len(full))
for m in modes:
    x=[R[f][m] for f in full]
    if not x: continue
    p=[R[f]['periodic']['check']['n']-R[f][m]['check']['n'] for f in full]
    print(f"{m:9s} sum_n {sum(r['check']['n'] for r in x)} util {100*sum(r['check']['util'] for r in x)/len(x):.2f}% WA/file {sum(r['check']['WA'] for r in x)/len(x)/1e6:.3f}m2 valid {sum(r['check']['valid'] for r in x)}/{len(x)} lost_in_export {sum(r['n_search']-r['n'] for r in x)} max_wall {max(r['wall'] for r in x)} periodic W/T/L {sum(a>0 for a in p)}/{sum(a==0 for a in p)}/{sum(a<0 for a in p)}")
