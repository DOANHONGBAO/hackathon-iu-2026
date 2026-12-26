# do dense blocks share a way of placing the large pieces? angles of the large pieces and direct neighbours, from the 160 files solved for the library
import json,glob,numpy as np,tmpl,collections
D='../../../data/extracted/ITHackathon-main/train/'; H=1501.98; seen=set(); per=[]; NB=collections.Counter(); S=[]
for fn in glob.glob('../../../kaggle/real/results/spade-ideas-r32-*/library_*.jsonl'):
    for l in open(fn):
        r=json.loads(l)
        if r['file'] in seen: continue
        seen.add(r['file']); G=tmpl.load(D+f"set_{r['file']}.json"); P=G['P']; amax=max(p['area'] for p in P); big=[p['area']>.35*amax and p['box'][0]/p['box'][1]>1.5 for p in P]
        share=sum(p['q']*p['area'] for p,b in zip(P,big) if b)/G['area']; nb=sum(p['q'] for p,b in zip(P,big) if b); rows=[]
        for b in r['blocks']:
            Q=[(i,(t+P[i]['phi'])%np.pi,t,x,y) for i,t,x,y in map(tuple,b['pls']) if big[i]]
            if len(Q)<4: continue
            a=np.array([q[1] for q in Q]); w=np.array([P[q[0]]['area'] for q in Q]); dev=lambda c:np.abs((a-c+np.pi/2)%np.pi-np.pi/2); c=min(a,key=lambda c:(w*np.minimum(dev(c),.35)).sum()); par=w[dev(c)<np.radians(6)].sum()/w.sum(); perp=w[dev(c+np.pi/2)<np.radians(6)].sum()/w.sum(); fab=min(np.degrees(dev(0)[np.argmin(np.abs(a-c))]),90)
            rows.append((b['k']*G['area']/b['w']/1500,par,perp,fab,b['k']))
        if rows: S.append((r['file'],share,nb,len(P),rows,P,big))
R=np.array([max(x[4])[:4] for x in S]); print(len(S),'files; large pieces: share of the set area median %.2f, pieces per set median %d of %d'%(np.median([x[1] for x in S]),np.median([x[2] for x in S]),np.median([sum(p['q'] for p in x[5]) for x in S])))
print('densest block of each file: large pieces lying parallel (within 6 deg), share of their area, 10/50/90 %:',np.percentile(R[:,1],[10,50,90]).round(2),' at right angles:',np.percentile(R[:,2],[10,50,90]).round(2)); print('main direction: along the cloth %.2f, across %.2f, slanted %.2f of files'%((R[:,3]<8).mean(),(R[:,3]>82).mean(),((R[:,3]>=8)&(R[:,3]<=82)).mean()))
x=[];y=[]
for s in S:
    z=np.array(s[4]); 
    if len(z)>=3: x+=list(z[:,1]-z[:,1].mean()); y+=list(z[:,0]-z[:,0].mean())
print('within a file: corr(parallel share, density) = %.2f over %d blocks'%(np.corrcoef(x,y)[0,1],len(x))); print('between files: corr(parallel share, density) = %.2f, corr(share of large, density) = %.2f, corr(large pieces per set, density) = %.2f'%(np.corrcoef(R[:,1],R[:,0])[0,1],np.corrcoef([s[1] for s in S],R[:,0])[0,1],np.corrcoef([s[2] for s in S],R[:,0])[0,1]))
# width fit: longest large piece against the cloth width
L=np.array([max(p['box'][0] for p,b in zip(s[5],s[6]) if b) for s in S]); W=np.array([np.average([p['box'][1] for p,b in zip(s[5],s[6]) if b],weights=[p['q'] for p,b in zip(s[5],s[6]) if b]) for s in S]); f=(1500/L)%1
for n,q in (('1500/length',f),('1500/width',(1500/W)%1)): print(n,'density by leftover part of a lane (0-.25,.25-.5,.5-.75,.75-1):',[(round(100*R[(q>=a)&(q<a+.25),0].mean(),2),int(((q>=a)&(q<a+.25)).sum())) for a in (0,.25,.5,.75)])
