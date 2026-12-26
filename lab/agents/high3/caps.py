import sys
R=[]
for t in sys.argv[1:]:
    for l in open('res/tr_%s.txt'%t):
        w=l.split(); R.append([float(x) for x in w[3:]]+[w[0]])
# mv l0 l1 d1 sepd clean cmp d file
print(len(R))
def ev(sel,cap=1e9,cap2=1e9):
    t=n=b=0
    for r in sel:
        d1=min(r[3],cap); t+=d1; n+=1
        if r[3]>cap: continue
        d2=r[4]-r[3]; 
        if r[2]>0:
            t+=min(d2,cap2)
            if d2>cap2: continue
        if r[5]: t+=r[6]; b+= r[7]<-1e-5
    return b/t,b,n,t
for c in (.01,.015,.02,.03,.04,.06,.08,.12,1e9): print('cap first %.3f better/s %.3f (n %d)'%((c,)+ev(R,c)[:2]), ' no second sep: %.3f'%ev(R,c,0)[0],' second cap .03: %.3f'%ev(R,c,.03)[0])
for mv in (0,1,2):
    S=[r for r in R if r[0]==mv]; e=ev(S); print('move',mv,'better/s %.3f  per try %.3f  secs/try %.3f'%(e[0],e[1]/e[2],e[3]/e[2]),'clean %.2f'%(sum(r[5] for r in S)/len(S)))
for f in sorted({r[8] for r in R}):
    S=[r for r in R if r[8]==f]; print(f,'better/s: all %.3f'%ev(S)[0],' '.join('cap%.2f %.3f'%(c,ev(S,c)[0]) for c in (.02,.04,.08)),' by move',' '.join('%.3f'%ev([r for r in S if r[0]==m])[0] for m in (0,1,2)))
rs=[r for r in R if r[2]>0]; print('first failed',len(rs),'rescued',sum(r[5] for r in rs),'better',sum(r[7]<-1e-5 for r in rs), 'first ok',len(R)-len(rs),'better',sum(r[7]<-1e-5 for r in R if r[2]==0))
# when first sep succeeds: share better by its duration
ok=sorted((r[3],r[7]<-1e-5) for r in R if r[2]==0); k=len(ok)//5
for i in range(5): s=ok[i*k:(i+1)*k]; print('success duration %.4f-%.4f better share %.3f'%(s[0][0],s[-1][0],sum(x[1] for x in s)/k))
