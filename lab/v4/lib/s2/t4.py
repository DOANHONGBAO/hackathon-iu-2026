import skel,sys,numpy as np
D='../../../../data/extracted/ITHackathon-main/train/set_%s.json'; t=float(sys.argv[1])
for f in sys.argv[2:]:
    for tl in ((-2.5,0.,2.5),(-6.,-3.,0.,3.,6.),(-9.,-6.,-3.,0.,3.,6.,9.)):
        s=skel.search(D%f,t,chains=6,k=2,tilts=tl); d=np.sort(200*s['area']/1500/s['w'])[::-1]; print(f,len(tl),'tilts n',s['n'],'steps',s['steps'],'table %.1f s'%s['table'],d.round(1).tolist(),flush=True)
