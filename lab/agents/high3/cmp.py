import sys,statistics as S,glob
def rd(t):
    d={}
    for f in glob.glob('D:/NCKH/HACKATHON-IU-2026/agents/high3/res/ab_%s_[0-9]*.txt'%t):
        for l in open(f):
            w=l.split()
            if w[2]=='BENCH': d[(w[0],w[1],w[3])]=(float(w[5]),float(w[6]),float(w[7]))
    return d
b=rd(sys.argv[1])
for t in sys.argv[2:]:
    x=rd(t); k=sorted(set(b)&set(x)); d=[x[q][1]-b[q][1] for q in k]
    print('%-10s n %d  base gain %.3f  this %.3f  diff %+.3f +- %.3f  wins %d losses %d'%(t,len(k),S.mean(b[q][1]-b[q][0] for q in k),S.mean(x[q][1]-x[q][0] for q in k),S.mean(d),S.stdev(d)/len(d)**.5,sum(v>1e-3 for v in d),sum(v<-1e-3 for v in d)),
      ' '.join('%s %+.2f'%(f,S.mean(x[q][1]-b[q][1] for q in k if q[0]==f)) for f in sorted({q[0] for q in k})))
