import sys; sys.argv=['x',sys.argv[1]]
src=open('work/v4/simil.py').read().split("rng=")[0]; exec(src)
own=Counter()
for i,s in enumerate(S):
    for r in set(s): own[r]+=1
print('pieces also found in ANOTHER file:',sum(1 for s in S for r in s if own[r]>1),'of',sum(map(len,S)))
big=[r for s in S for r in set(s) if r[0]>250]; print('large pieces (side>250 mm) also in another file:',sum(1 for r in big if own[r]>1),'of',len(big))
