"""vars.py FILE... : paired comparison of the VAR lines (column 0 = default)"""
import sys,statistics as S,collections
R=collections.defaultdict(list); H=None
for f in sys.argv[1:]:
    for l in open(f):
        t=l.split()
        if 'VAR' in t:
            i=t.index('VAR'); R[t[0]].append([float(x) for x in t[i+4:]])
A=[r for v in R.values() for r in v]; n=len(A[0])
print(len(A),'pairs from',len(R),'files; gain of the default %.3f'%S.mean(r[1]-r[0] for r in A))
for x in range(2,n):
    d=[r[x]-r[1] for r in A]
    print('variant',x-1,'minus default %+.3f +- %.3f'%(S.mean(d),S.stdev(d)/len(d)**.5),' wins',sum(e>.005 for e in d),'losses',sum(e<-.005 for e in d),' per file',{f:round(S.mean(r[x]-r[1] for r in v),2) for f,v in R.items()})
