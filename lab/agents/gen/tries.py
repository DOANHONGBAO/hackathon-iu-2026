import glob,re,sys
import numpy as np
R=[]
for p in glob.glob(sys.argv[1]):
    for l in open(p):
        if 'TRY ' not in l: continue
        a=l.split('TRY ')[1].split(); mv=int(a[0]); t=list(map(float,a[1:5])); res=float(a[5]); i=a.index('T1'); j=a.index('T2')
        f=lambda v:[float(x) for x in v.split(',')] if v else []
        T1=f(a[i+1]) if j>i+1 else []; T2=f(a[j+1]) if len(a)>j+1 else []
        R.append((mv,*t,res,T1,T2))
print(len(R),'tries'); tot=sum(r[4] for r in R)
for mv in (0,1,2):
    q=[r for r in R if r[0]==mv]
    if not q: continue
    c1=[r for r in q if not r[7]]; c2=[r for r in q if r[7] and r[5]<9]; bad=[r for r in q if r[5]>=9]
    g=lambda s:'n %d share of time %.2f; ms prep %.0f sep1 %.0f sep2 %.0f compact %.0f; improves %.3f iter1 %.1f iter2 %.1f'%(len(s),sum(r[4] for r in s)/tot,*[1e3*np.mean([x(r) for r in s]) for x in (lambda r:r[1],lambda r:r[2]-r[1],lambda r:r[3]-r[2],lambda r:r[4]-r[3])],np.mean([r[5]<1-1e-6 for r in s]),np.mean([len(r[6]) for r in s]),np.mean([len(r[7]) for r in s])) if s else '-'
    print('move',mv,'\n  first time clean',g(c1),'\n  clean after more room',g(c2),'\n  failed',g(bad))
ok=[r[6] for r in R if not r[7] and r[6]]; no=[r[6] for r in R if r[7]]
print('loss after i iterations: clean quantiles 50/90/97 | not clean 3/10/50')
for i in (0,1,2,3,5,8,12,16,20,30):
    a=[min(x[:i+1]) for x in ok if len(x)>i]; b=[min(x[:i+1]) for x in no if len(x)>i]
    if len(a)>5 and len(b)>5: print(i,len(a),np.percentile(a,[50,90,97]).round(),len(b),np.percentile(b,[3,10,50]).round())
print('gain by class (sum of relative shortening in %, per second)')
for nm,c in (('clean at once (<=2 it)',lambda r:not r[7] and r[5]<9 and len(r[6])<=3),('clean 3-10 it',lambda r:not r[7] and r[5]<9 and 3<len(r[6])<=11),('clean later',lambda r:not r[7] and r[5]<9 and len(r[6])>11),('more room',lambda r:r[7] and r[5]<9),('failed',lambda r:r[5]>=9)):
  for mv in (0,1,2):
    s=[r for r in R if r[0]==mv and c(r)]
    if not s: continue
    g=100*sum(max(0,1-r[5]) for r in s); t=sum(r[4] for r in s); near=np.mean([r[5]<1.002 for r in s])
    print(nm,'move',mv,'n',len(s),'gain %.2f in %.0f s = %.3f/s'%(g,t,g/t),'accepted-ish %.2f'%near,'same as before %.2f'%np.mean([abs(r[5]-1)<1e-5 for r in s]))
