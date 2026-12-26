# the replay of policy.py with a limit in minutes per file
import io,contextlib
with contextlib.redirect_stdout(io.StringIO()): exec(open('policy.py').read().split("print('every file k runs")[0])
def play(cap,near,trials=400):
    u=[];t=[];s=[];mx=0
    for _ in range(trials):
        a=b=c=0
        for f in F:
            n=bl=m=0
            for i in rng.permutation(len(D[f])):
                r=D[f][i]
                if m and (S(f,bl,n+1)<-near or m+292/60>cap+.34): break
                e=early(r); rn=at(r['N'],T0,0) if e else r['n']; rb=at(r['P'],T0,0) if e else max(x for _,x in r['P']); m+=3 if e else 292/60; n=max(n,rn); bl=max(bl,rb)
            a+=U(f,n); b+=m; c+=n; mx=max(mx,m)
        u.append(a/len(F)); t.append(b/len(F)); s.append(c)
    return 'score %.2f (single passes %.2f to %.2f), sets %.1f, %.1f min per file, longest %.1f'%(np.mean(u),*np.percentile(u,(5,95)),np.mean(s),np.mean(t),mx)
for cap in (5,10,15,20): print('at most',cap,'min:',*('X=%.1f %s;'%(x,play(cap,x)) for x in (.5,1.)),sep='\n   ')
