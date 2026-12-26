# is the score low when the pieces are large? 40 desktop files, mean of all 5-minute runs
import json,re,glob,sys,numpy as np
sys.path.insert(0,'work/v4/lib'); import tmpl
D='data/extracted/ITHackathon-main/train/'; R={}
for f in ('t8all_1','t8all_2','t8old_2','t8m8_1','t8d','t8b','t8c'):
    try: L=open(f'work/v4/{f}.txt').read().splitlines()
    except OSError: continue
    n0=0
    for l in L:
        m=re.match(r'(\d{6}) .*?"n":(\d+).*?"util":([\d.]+).*?best ([\d.]+)%',l.replace('\t',' '))
        if m: n0+=1; R.setdefault(m[1],[]).append((int(m[2]),100*float(m[3]),float(m[4])))
    print(f,n0)
rows=[]
for f,v in R.items():
    I=tmpl.load(D+f'set_{f}.json'); a=I['area']; v=np.array(v); big=max(p['box'][0]*p['box'][1] for p in I['P']); lng=max(p['box'][0] for p in I['P']); n=np.median(v[:,0])
    rows.append((a/1e6,max(p['area'] for p in I['P'])/1e6,lng,v[:,0].mean(),v[:,1].mean(),v[:,2].mean(),(n+1)*a/9e4,f))
X=np.array([r[:7] for r in rows]); print(len(rows),'files; corr of score with set area %.2f, largest piece %.2f, longest %.2f'%tuple(np.corrcoef(X[:,4],X[:,i])[0,1] for i in range(3)))
print('corr of block density with set area %.2f, largest piece %.2f, longest %.2f'%tuple(np.corrcoef(X[:,5],X[:,i])[0,1] for i in range(3)))
o=np.argsort(X[:,1])
for q in np.array_split(o,4): print('largest piece %.3f-%.3f m2: %2d files, set %.2f m2, sets %.1f, score %.2f, block %.2f, one more set needs %.2f, rounding loss (block-score) %.2f'%(X[q,1].min(),X[q,1].max(),len(q),X[q,0].mean(),X[q,3].mean(),X[q,4].mean(),X[q,5].mean(),X[q,6].mean(),(X[q,5]-X[q,4]).mean()))
print('few sets:'); 
for i in np.argsort(X[:,3])[:12]: print(rows[i][7],'set %.2f m2 largest %.3f longest %.0f sets %.1f score %.1f block %.1f next needs %.1f'%tuple(X[i]))
