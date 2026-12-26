import skel,sys,numpy as np
D='../../../../data/extracted/ITHackathon-main/train/set_%s.json'; t=float(sys.argv[1])
for f in sys.argv[2:]:
    for thr in (.12,.04,0.):
        s=skel.search(D%f,t,chains=4,thr=thr,tilts=(-2.5,0.,2.5)); print(f,'pieces over %d %%'%(100*thr),'n',s['n'],'share %.3f'%(s['big']/s['area']),'steps',s['steps'],[round(float(200*s['area']/1500/w),1) for w in np.sort(s['w'])],flush=True)
