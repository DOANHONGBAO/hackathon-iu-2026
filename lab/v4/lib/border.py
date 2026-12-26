# pieces lying along the cloth right at its two edges ("border rows"): in winning and losing runs of the threshold files
import json,sys,numpy as np; sys.path.insert(0,'lib'); import tmpl
top={'000113':12,'000438':13,'000522':38,'000532':23,'000577':12,'000618':20,'000668':21,'000672':26}
for k in top:
    r=[]
    for d in ('t8','t8b','t8old_2','t8all_1','t8all_2','t8c','t8d'):
        try: J=json.load(open(f'{d}/{k}.json'))['placements']
        except Exception: continue
        Z=[tmpl.piece(np.array(p['vertices'],float)) for p in J]; V=[np.array(p['vertices'],float) for p in J]; am=max(z['area'] for z in Z); L=0; X=0; big=0
        for z,v in zip(Z,V):
            if z['area']<.2*am: continue
            big+=z['area']; al=np.degrees(z['phi'])%180; al=min(al,180-al)
            if z['box'][0]>1.4*z['box'][1] and al<15 and (v[:,1].min()<12 or v[:,1].max()>1488): L+=np.ptp(v[:,0]); 
        r.append((len({p['set_id'] for p in J}),round(100*L/12000)))
    print(k,'top',top[k],'| sets: % of both edges covered by large pieces lying along them ->',sorted(r,reverse=True))
