# files whose set count changes from run to run: how often the higher count comes with one run and with the ten-minute rule, and how the failed runs looked
import io,contextlib
with contextlib.redirect_stdout(io.StringIO()): exec(open('policy.py').read().split("print('every file k runs")[0])
for f in F:
    N=[r['n'] for r in D[f]]; h=max(N)
    if min(N)==h: continue
    miss=[(round(S(f,at(r['P'],T0,0),at(r['N'],T0,0)+1),2),round(S(f,max(b for _,b in r['P']),r['n']+1),2)) for r in D[f] if r['n']<h]
    w=0; T=4000
    for _ in range(T):
        n=bl=m=0
        for i in rng.permutation(len(N)):
            r=D[f][i]
            if m and (S(f,bl,n+1)<-.5 or m+292/60>10.34): break
            e=early(r); n=max(n,at(r['N'],T0,0) if e else r['n']); bl=max(bl,at(r['P'],T0,0) if e else max(x for _,x in r['P'])); m+=3 if e else 292/60
        w+=n==h
    print(f,'sets',N,'high count: one run %.0f %%, ten-minute rule %.0f %%'%(100*N.count(h)/len(N),100*w/T),'| failed runs, room at 3 min / end:',miss)
