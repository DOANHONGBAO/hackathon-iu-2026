import json,sys,math
from collections import Counter
for f in sys.argv[1:]:
    p=f'agents/weak3/blk/{f}.json'; B=json.load(open(p)); b=B[0]; w=b['w']; c=Counter(); H=1499.98
    P=b['pls']
    for a in P:
        for q in P:
            if a[0]==q[0] and abs(a[3]+q[3]-H)<.05 and abs(math.cos(a[1]-q[1])+1)<1e-4: c[round((a[2]+q[2])%w,1)]+=1
    s=c.most_common(2); print(f,s,len(P)); s=s[0][0]
    v=[(a[2]+q[2])%w for a in P for q in P if a[0]==q[0] and abs(a[3]+q[3]-H)<.05 and abs(((a[2]+q[2])-s+w/2)%w-w/2)<.06]; s=sum(v)/len(v)
    for a in P: a[2]=(a[2]-s/2)%w
    json.dump(B,open(p,'w'))
