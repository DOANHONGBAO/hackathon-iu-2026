import lanes,numpy as np,json,tmpl,time
p='../../../data/extracted/ITHackathon-main/train/set_%s.json'; I=json.load(open(p%'000031')); G=tmpl.load(p%'000031'); PR=[lanes.profiles(I['pieces'][i]['vertices']) for i in range(len(I['pieces']))][:7]; r=np.random.default_rng(0); B=60; n=len(PR)
a=np.argsort(r.random((B,n)),1),r.integers(0,4,(B,n)),r.normal(0,100,B).astype(np.float32),r.choice([.05,.5],B).astype(np.float32)
u=lanes.build(PR,*a); v=lanes.build_c(lanes.fast(),lanes.pack(PR),*a); print('C against numpy: period',np.abs(u[0]-v[0]).max(),'x',np.abs(u[1]-v[1]).max(),'cells differ',(u[2]!=v[2]).sum())
for f in ('000000','000121','000415','000806','000923','000031'):
    for thr in (.12,.35):
        o,s=lanes.search(p%f,2.5,thr=thr); print(f,thr,'pieces',s['n'],'tried',s['tried'],'share of area %.2f fill %.3f'%(s['large'],s['fill']),'periods',[round(x['own']) for x in o],'89 %% block: %.0f'%s['target'])
