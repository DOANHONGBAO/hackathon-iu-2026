import skel,sys,time,numpy as np
from concurrent.futures import ThreadPoolExecutor
D='../../../../data/extracted/ITHackathon-main/train/set_%s.json'; t=float(sys.argv[1])
def g(f,k,tl): s=skel.search(D%f,t,chains=4,k=k,tilts=tl); return 'n %d steps %d '%(s['n'],s['steps'])+str([round(float(100*k*s['area']/1500/w),1) for w in np.sort(s['w'])])
for f in sys.argv[2:]:
    for n,k,tl in (('k2',2,(0.,)),('k2 tilts 2.5',2,(-2.5,0.,2.5)),('k2 tilts 1.5 3',2,(-3.,-1.5,0.,1.5,3.)),('k4',4,(0.,)),('k4 tilts 2.5',4,(-2.5,0.,2.5))): print(f,n,g(f,k,tl),flush=True)
