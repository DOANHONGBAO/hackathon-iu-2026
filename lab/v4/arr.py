# how layouts of one file differ between runs: angle (mod 180) of every piece type, and a picture
import json,sys,math,collections,numpy as np
import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
f=sys.argv[1]; runs=sys.argv[2:]
I=json.load(open(f'data/extracted/ITHackathon-main/train/set_{f}.json')); P={p['id']:p for p in I['pieces']}
def ar(v): v=np.array(v); x,y=v.T; return abs(np.dot(x,np.roll(y,-1))-np.dot(y,np.roll(x,-1)))/2
A={i:ar(p['vertices']) for i,p in P.items()}; order=sorted(A,key=lambda i:-A[i]*P[i]['quantity']); big=max(A.values())
def ang(i,v):
    o=np.array(P[i]['vertices']); v=np.array(v); k=max(range(1,len(o)),key=lambda a:np.hypot(*(o[a]-o[0]))); a,b=o[k]-o[0],v[k]-v[0]
    return math.degrees(math.atan2(b[1],b[0])-math.atan2(a[1],a[0]))%180
fig,ax=plt.subplots(len(runs),1,figsize=(13,3.5*len(runs))); cm=plt.get_cmap('tab20')
for a,r in zip(np.atleast_1d(ax),runs):
    L=json.load(open(r))['placements']; n=len({q['set_id'] for q in L}); H=collections.defaultdict(collections.Counter)
    for q in L: H[q['piece_id']][round(ang(q['piece_id'],q['vertices'])/3)*3%180]+=1
    print(r,n,'sets')
    for i in order[:6]: print('   %s qty %d, %.0f %% of the set, angles'%(i,P[i]['quantity'],100*A[i]*P[i]['quantity']/sum(A[j]*P[j]['quantity'] for j in A)),H[i].most_common(7))
    for q in L: v=np.array(q['vertices']); a.fill(*v.T,fc=cm(order.index(q['piece_id'])%20) if A[q['piece_id']]>.3*big else '#d9d9d9',ec='k',lw=.3)
    a.set_xlim(0,6000); a.set_ylim(0,1500); a.set_aspect('equal'); a.set_title(f'{f}   {r.split("/")[-2]}   {n} sets',fontsize=10)
plt.tight_layout(); plt.savefig(f'reports/v4/arr_{f}.png',dpi=110)
