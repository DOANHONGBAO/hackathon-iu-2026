import statistics as st
R=lambda a:{tuple(l.split()[1:3]):tuple(map(float,l.split()[3:5])) for l in open(f'D:/NCKH/HACKATHON-IU-2026/agents/weak3/hop_{a}.txt')}
O,E,S=R('O'),R('E'),R('S')
for n,A in (('EDGE',E),('EDGE+SIMPL',S)):
    k=[x for x in A if x in O]
    for w,i in (('after compaction',0),('after hopping',1)):
        d=[A[x][i]-O[x][i] for x in k]
        if len(d)>1: print(f'{n} {w}: {st.mean(d):+.3f} +- {st.stdev(d)/len(d)**.5:.3f} (n={len(d)}, better {sum(v>0 for v in d)})')
    F={}
    for x in k: F.setdefault(x[0],[]).append(A[x][1]-O[x][1])
    m=[st.mean(v) for v in F.values()]
    if len(m)>1: print(f'   per file {st.mean(m):+.3f} +- {st.stdev(m)/len(m)**.5:.3f};  best block per file', ' '.join('%s %+.2f'%(f[4:10],max(A[x][1] for x in k if x[0]==f)-max(O[x][1] for x in k if x[0]==f)) for f in F))
print('hop gain without the change %.2f'%st.mean(b-a for a,b in O.values()))
