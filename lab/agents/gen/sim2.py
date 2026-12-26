import glob,re,sys,heapq
import numpy as np
C={} # (file,start,level) -> dict(k,r,d0,took,inc list)
for p in sys.argv[1].split(','):
  for q in glob.glob(p):
    for l in open(q):
        m=re.match(r'(\S+) POOL (\d+) (\w) k(\d+) r([\d.]+) (.*)',l)
        if not m: continue
        f,i,c=m[1],int(m[2]),m[3]; e=C.setdefault((f,i,c),dict(k=int(m[4]),r=float(m[5]),d={}))
        t=re.search(r'took ([\d.]+)',m[6])
        if t: e['took']=float(t[1])
        for a,b in re.findall(r'(\d+):([\d.]+)',m[6]): e['d'][int(a)]=float(b)
F=sorted({k[0] for k in C}); inc={'A':[],'B':[]}; late={}; d0={}
for f in F:
    for c in 'AB':
        v=[e for k,e in C.items() if k[0]==f and k[2]==c]
        x=np.array([e['d'][0] for e in v]); y=np.array([e['d'].get(2,np.nan) for e in v])
        d0[f,c]=(x.mean(),x.std(ddof=1)); print(f,c,'n',len(v),'d0 %.2f sd %.2f'%d0[f,c],'after 2 slices %.2f sd %.2f'%(np.nanmean(y),np.nanstd(y)),'corr(d0,gain) %.2f'%np.corrcoef(x,y-x)[0,1],'max %.2f'%np.nanmax(y),'took',round(np.mean([e['took'] for e in v]),2))
        for e in v:
            if 2 in e['d']: inc[c].append((e['d'][0]-x.mean(),e['d'][1]-e['d'][0],e['d'][2]-e['d'][1]))
            for s in range(3,31):
                if s in e['d']: late.setdefault(s,[]).append(e['d'][s]-e['d'][s-1])
print('mean gain per slice', {c:np.round(np.mean([x[1:] for x in inc[c]],0),2) for c in 'AB'}); print({s:(round(np.mean(v),3),len(v)) for s,v in sorted(late.items())})
if len(sys.argv)<3: sys.exit()
lt={s:np.array(late[3]) for s in range(3,200)}
for s in range(3,200): # smooth: pool neighbours
    v=[x for q in range(max(3,s-1-s//4),s+2+s//4) for x in late.get(q,[])]; lt[s]=np.array(v or [x for q in sorted(late)[-6:] for x in late[q]])
IA,IB=np.array(inc['A']),np.array(inc['B'])
def new(rng,sd,lev):
    """a start: densities before hopping are normal, the gains of slice 1 and 2 come from a similar start of the pool"""
    I=IA if lev=='A' else IB
    z=rng.normal(0,sd); w=np.exp(-0.5*((I[:,0]-z)/0.3)**2)+1e-6; j=rng.choice(len(I),p=w/w.sum())
    return z,I[j,1],I[j,2]
def run(rng,sch,T=1130.0,th=4,r=1.0,sd=0.75):
    """sch: lev, S (rung sizes in slices), eta, stop (share of the time with new starts), m (lines at the end), hopat for the old schedule"""
    now=[0.0]*th; L=[]; rung={}; cost=dict(A=2.4,B=6.8)[sch['lev']]*r; mu=dict(A=0.0,B=0.33)[sch['lev']]
    T=T/th
    ev=[(0.0,i) for i in range(th)]; heapq.heapify(ev)
    while ev:
        t,i=heapq.heappop(ev)
        for l in L:
            if l['busy'] and l['end']<=t+1e-9: l['busy']=0; l['d']=l['nd']; 
        if t>=T-1: continue
        free=[l for l in L if not l['busy']]
        def hop(l):
            s=l['s']=l['s']+1; g=l['g'][s-1] if s<=2 else rng.choice(lt[min(s,199)]); l['nd']=l['d']+g; l['busy']=1; l['end']=t+5*r; heapq.heappush(ev,(t+5*r,i))
        if 'old' in sch:
            if t<sch['old']*T: z=new(rng,sd,sch['lev']); L.append(dict(d=mu+z[0],nd=mu+z[0],g=z[1:],s=0,busy=1,end=t+cost)); heapq.heappush(ev,(t+cost,i)); continue
            p=(t/T-sch['old'])/(1-sch['old']); m=int(max(2,3*th*(1-1.3*p))); v=sorted(L,key=lambda l:-l['d'])[:m]; v=[l for l in v if not l['busy']] or free; hop(min(v,key=lambda l:l['s'])); continue
        if t>=sch['stop']*T:
            v=sorted(L,key=lambda l:-l['d'])[:sch['m']]; v=[l for l in v if not l['busy']] or free
            if v: hop(min(v,key=lambda l:l['s'])); continue
        # halving on the hopping time
        S=sch['S']; pick=None
        run_on=[l for l in free if l['s'] not in S and l['s']>0 or l['s']==0 and S[0]!=0]
        if run_on: hop(run_on[0]); continue
        for q in reversed(range(len(S))):
            v=[l for l in L if l['s']>=S[q] and not (l['busy'] and l['s']<=S[q])]
            for l in v: l.setdefault('at',{}).setdefault(q,l['d'])
            v.sort(key=lambda l:-l['at'][q])
            c=[l for l in v[:int(len(v)/sch['eta'])] if l['s']==S[q] and not l['busy']]
            if c and q<len(S)-1 or c and S[q]<60 and q==len(S)-1: pick=c[0]; break
        if pick: hop(pick); continue
        z=new(rng,sd,sch['lev']); L.append(dict(d=mu+z[0],nd=mu+z[0],g=z[1:],s=0,busy=1,end=t+cost)); heapq.heappush(ev,(t+cost,i))
    return max(l['d'] for l in L),len(L)
N=int(sys.argv[2])
sc={'now .3 A':dict(lev='A',old=.3),'now .15 A':dict(lev='A',old=.15),'now .5 A':dict(lev='A',old=.5),'now .3 B':dict(lev='B',old=.3)}
for lev in 'AB':
    for S in ((0,2,4,8,16),(0,1,2,4,8),(1,2,4,8,16),(2,4,8,16),(2,3,5,8)):
        for eta in (1.5,2,3,4):
            for stop in (.7,.85): sc[f'{lev} S{S} eta{eta} stop{stop}']=dict(lev=lev,S=S,eta=eta,stop=stop,m=3)
R=[]
for n,s in sc.items():
    for r in ((1.0,) if len(sys.argv)<4 else (1.0,)):
        v=[run(np.random.default_rng(j),s,r=r) for j in range(N)]; R.append((np.mean([x[0] for x in v]),n,r,np.mean([x[1] for x in v]),np.std([x[0] for x in v])/N**.5))
for x in sorted(R,reverse=True)[:22]+[x for x in R if 'now' in x[1]]: print('%.3f %s r%.1f starts %.0f se %.3f'%x)
