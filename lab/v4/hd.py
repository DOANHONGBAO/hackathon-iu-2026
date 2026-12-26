# mean gain of every hop setting and its difference to the first one, with standard error
import glob,re,sys,statistics as S
R=[]; U={}
for p in sorted(glob.glob(sys.argv[1])):
    k=0
    for l in open(p):
        m=re.search(r'HOPT ([\d.]+) (.*)',l)
        if m: R.append([float(x)-float(m[1]) for x in re.findall(r'[\d.]+',m[2])])
        h=re.search(r'tries \[([^\]]+)\] separated \[([^\]]+)\] better \[([^\]]+)\]',l)
        if h:
            a=[list(map(int,x.split(','))) for x in h.groups()]
            for j in range(len(a[0])): u=U.setdefault(j,[0,0,0]); u[0]+=a[0][j]; u[1]+=a[1][j]; u[2]+=a[2][j]
for i in range(len(R[0])):
    d=[r[i]-r[0] for r in R]; print(i,'gain %.2f diff %+.2f +- %.2f'%(S.mean(r[i] for r in R),S.mean(d),S.stdev(d)/len(d)**.5))
print(len(R),'blocks; moves (re-place, exchange, flip, fill): tries, clean, better',{j:(u[0],round(u[1]/max(u[0],1),2),round(u[2]/max(u[0],1),3)) for j,u in U.items()})

T={}
for p in glob.glob(sys.argv[1]):
    seen={}
    for l in open(p):
        if 'HOP k' not in l: continue
        a=re.search(r'HOP k\d+ ([\d.]+)',l)[1]; i=seen.get(a,0); seen[a]=i+1
        if i>=len(R[0]): continue
        t=list(map(float,re.search(r'separated ([\d.]+) failed ([\d.]+) compaction ([\d.]+)',l).groups())); f=lambda k: sum(map(int,re.search(k+r' \[([^\]]+)',l)[1].split(',')))
        r=T.setdefault(i,[0]*5); r[0]+=1; r[1]+=f('tries'); r[2]+=f('separated'); r[3]+=t[2]; r[4]+=t[0]+t[1]
for i,r in sorted(T.items()): print(i,'tries per run %.0f, ms per compaction %.0f, other ms per try %.0f'%(r[1]/r[0],1e3*r[3]/r[2],1e3*r[4]/r[1]))
