# blocks of one file against each other: does a denser block have more large pieces lying along the cloth at its edges?
import json,glob,numpy as np,tmpl
D='../../../data/extracted/ITHackathon-main/train/'; H=1501.98; S={}
for fn in glob.glob('../../../kaggle/real/results/spade-ideas-r32-*/library_*.jsonl'):
    for l in open(fn): r=json.loads(l); S.setdefault(r['file'],r['blocks'])
rows=[];A=[];B=[];win=n=0;has=[];best=[]
for f,bl in S.items():
    I=json.load(open(D+f'set_{f}.json')); G=tmpl.load(D+f'set_{f}.json'); am=max(p['area'] for p in G['P']); V=[]
    for b in bl:
        L=0; al=0; tot=0
        for i,t,x,y in map(tuple,b['pls']):
            p=G['P'][i]
            if p['area']<.2*am or p['box'][0]<1.4*p['box'][1]: continue
            a=np.degrees(t+p['phi'])%180; a=min(a,180-a); tot+=p['area']
            if a<15:
                al+=p['area']; v=(np.array(I['pieces'][i]['vertices'],float)-p['c'])@np.array([[np.cos(t),np.sin(t)],[-np.sin(t),np.cos(t)]])
                if v[:,1].min()+y<14 or v[:,1].max()+y>H-14: L+=np.ptp(v[:,0])
        V.append((b['k']*G['area']/b['w']/15,100*L/2/b['w'],100*al/max(tot,1)))
    V=np.array(V); 
    if len(V)<3: continue
    A+=list(V[:,1]-V[:,1].mean()); B+=list(V[:,0]-V[:,0].mean()); has.append(V[:,1].max()>40); best.append(V[V[:,0].argmax(),1])
    m=V[:,1]>40
    if m.any() and (~m).any(): n+=1; win+=V[m,0].max()>V[~m,0].max(); rows.append(V[m,0].max()-V[~m,0].max())
print(len(has),'files; files where some block covers > 40 %% of the edges: %d; best block does: %d'%(sum(has),sum(np.array(best)>40))); print('within a file corr(edge cover, density) %.2f over %d blocks'%(np.corrcoef(A,B)[0,1],len(A))); print('files with both kinds: %d, the kind with edge rows is denser in %d; mean difference %+.2f +- %.2f'%(n,win,np.mean(rows),np.std(rows)/len(rows)**.5))
