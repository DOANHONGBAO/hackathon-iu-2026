import sys,random
R='D:/NCKH/HACKATHON-IU-2026/agents/high3/res/fx_%s.txt'
def rd(t):
    d={}; c={}
    for l in open(R%t):
        w=l.split(); k=(w[0],w[1]); c[k]=c.get(k,-1)+1; d[k+(c[k],)]=[float(x) for x in w[3:]]
    return d
def rates(rows): # tries/s, clean/s, better/s, near/s
    s=[sum(r[i] for r in rows) for i in range(6)]
    return [s[0]/s[5],s[1]/s[0],s[1]/s[5],s[2]/s[5],s[3]/s[5],s[4]/s[5]]+s[:5]
b=rd(sys.argv[1]); rnd=random.Random(1)
print('%-8s %8s %7s %8s %9s %9s %9s'%('tag','tries/s','clean%','clean/s','better/s','<.05%/s','<.2%/s'))
for t in sys.argv[1:]:
    x=rd(t); k=sorted(set(b)&set(x)); r=rates([x[q] for q in k]); q0=rates([b[q] for q in k])
    print('%-8s %8.2f %7.1f %8.2f %9.4f %9.4f %9.4f  n %s'%(t,r[0],r[1]*100,*r[2:6],[int(v) for v in r[6:]]))
    if t!=sys.argv[1]:
        o=[[],[],[],[],[],[]]
        for _ in range(500):
            s=[rnd.choice(k) for _ in k]; a=rates([x[q] for q in s]); c=rates([b[q] for q in s])
            for i in range(6): o[i].append(a[i]/max(c[i],1e-9))
        for v in o: v.sort()
        print('   ratio ',' '.join('%.2f[%.2f-%.2f]'%(r[i]/max(q0[i],1e-9),o[i][40],o[i][460]) for i in range(6)))
