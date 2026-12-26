import sys
R=[]
for t in sys.argv[1:]:
    for l in open('res/tr_%s.txt'%t):
        w=l.split(); R.append([float(x) for x in w[3:]]+[w[0]])
# 0 mv 1 l0 2 l1 3 d1 4 sepd 5 clean 6 cmp 7 d 8 e1 9 etot 10 file
def ev(sel,cap=1e12,cap2=1e12,mvs=(0,1,2)):
    t=b=0;D=set();g=0
    for r in sel:
        if r[0] not in mvs: continue
        f=min(1,cap/max(r[8],1)); t+=r[3]*f
        if f<1: continue
        if r[2]>0:
            e2=r[9]-r[8]; f=min(1,cap2/max(e2,1)); t+=(r[4]-r[3])*f
            if f<1: continue
        if r[5]:
            t+=r[6]
            if r[7]<-1e-5: b+=1; D.add((r[10],round(r[7],5))); g-=r[7]
    return b/t,len(D)/t,g/t*100,b,len(D),t
for f in ['all']+sorted({r[10] for r in R}):
    S=[r for r in R if f=='all' or r[10]==f]
    print(f,len(S),'evals first: ok median %d, fail median %d'%(sorted(r[8] for r in S if r[2]==0)[sum(r[2]==0 for r in S)//2],sorted(r[8] for r in S if r[2]>0)[sum(r[2]>0 for r in S)//2]))
    for c in (2e3,4e3,8e3,16e3,32e3,64e3,1e12):
        a,b_,c_=ev(S,c,c),ev(S,c,0),ev(S,c)
        print('  cap %8.0f  better/s %.3f distinct/s %.3f gain/s %.4f (n %d, distinct %d, %.0f s) | no second: %.3f %.3f %.4f'%(c if c<1e9 else 0,*a,*b_[:3]))
