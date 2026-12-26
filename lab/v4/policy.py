# old five-minute desktop runs replayed: a file gets another run only while its best block is close to one more set (cap 6 runs = 30 min); order of the runs shuffled
import numpy as np,collections,re
src=open('stopstudy.py').read().split("R5=[r for")[0].replace("(('t8all_1',292),('t8all_2',292),('t8y_1',584),('t8x2_1',584))","(('t8all_1',292),('t8all_2',292),('t8old_2',292),('t8',292),('t8b',292),('t8c',292),('t8d',292),('t8x_1',292))").replace('for r in (38,39,40,41)','for r in ()'); exec(src)
D=collections.defaultdict(list)
for r in R:
    if r['P']: D[r['f']].append(r)
F=[f for f in D if len(D[f])>=4]; print(len(F),'files, runs per file',collections.Counter(len(D[f]) for f in F))
T0=180
def early(r): # the stop rule inside a run: (sets, minutes)
    n=at(r['N'],T0,0); b=at(r['P'],T0,0)
    return S(r['f'],b,n+1)<-.5
U=lambda f,n:100*n*area(f)/9e6
rng=np.random.default_rng(1)
def play(cap,near,trials=400):
    u=[];t=[]; s=[]
    for _ in range(trials):
        a=b=c=0
        for f in F:
            V=[D[f][i] for i in rng.permutation(len(D[f]))][:cap]; n=0; bl=0; m=0
            for r in V:
                e=early(r) and near>-90; 
                rn=at(r['N'],T0,0) if e else r['n']; rb=at(r['P'],T0,0) if e else max(x for _,x in r['P'])
                m+=T0/60 if e else 292/60; n=max(n,rn); bl=max(bl,rb)
                if near>-90 and S(f,bl,n+1)<-near: break
            a+=U(f,n); b+=m; c+=n
        u.append(a/len(F)); t.append(b/len(F)); s.append(c)
    return np.mean(u),np.mean(s),np.mean(t),np.std(u)
print('every file k runs, no stopping:'); [print('  k=%d score %.2f sets %.1f, %.1f min per file (spread between tries %.2f)'%((k,)+play(k,-99))) for k in (1,2,3,4)]
print('stop rule + further runs only while less than X % is missing (at most 4 runs per file available):')
for near in (0,.3,.5,.8,1.,1.5): print('  X=%.1f: '%near,*('up to %d runs: %.2f / %.1f sets / %.1f min;'%((k,)+play(k,near)[:3]) for k in (1,2,4)))
