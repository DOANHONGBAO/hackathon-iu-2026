import skel,sys,numpy as np
D='../../../../data/extracted/ITHackathon-main/train/set_%s.json'; t=float(sys.argv[1]); need={'000113':90.4,'000438':87.6,'000522':90.0,'000532':88.5,'000577':87.3,'000618':87.9,'000668':89.6,'000672':90.8}
for f in sys.argv[2:]:
    for k in (2,4):
        s=skel.search(D%f,t,chains=6,k=k,tilts=(-2.5,0.,2.5)); d=np.sort(100*k*s['area']/1500/s['w'])[::-1]
        print(f,'k',k,'n',s['n'],'large share %.3f'%(s['big']*2/k/s['area'] if 0 else s['big']/s['area']/(k/2)),'needed',need[f],'skeletons',d.round(1).tolist(),flush=True)
