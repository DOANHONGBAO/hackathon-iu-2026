# for every desktop file: usual set count at 5 min, best ever, room for one more, and what one more set adds to the 40-file mean
import io,contextlib
with contextlib.redirect_stdout(io.StringIO()): exec(open('policy.py').read().split("print('every file k runs")[0])
L=[]
for f in F:
    a=[r for r in D[f] if r['src'] in('t8all_1','t8all_2')]; n=max(r['n'] for r in a); m=max(r['n'] for r in D[f]); lo=min(r['n'] for r in a)
    rm=[S(f,max(b for _,b in r['P']),n+1) for r in D[f]]; L.append((max(rm),f,lo,n,m,sum(r['n']>=n+1 for r in D[f]),len(D[f]),np.mean(rm),U(f,1),U(f,1)/40))
L.sort(reverse=True); print('mean now',np.mean([U(f,np.mean([r['n'] for r in D[f] if r['src'] in('t8all_1','t8all_2')])) for f in F]))
print('file   t8all lo/hi, best ever, times above hi, room for hi+1: best run / mean, one set = % of file, on the mean')
for r in L[:22]: print(r[1],r[2],r[3],r[4],f'{r[5]}/{r[6]}',f'{r[0]:+.2f} {r[7]:+.2f}  {r[8]:.1f} %  {r[9]:.3f}')
