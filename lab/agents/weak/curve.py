# curve.py TAG[=dir] ... -- ids : remaining mm over the length after some seconds, best over all plans
import sys,re
a=sys.argv[1:]; k=a.index('--'); ids=a[k+1:]; T=(5,10,20,30,40,60)
for tg in a[:k]:
    base = 'work/v4/ec_base_set_%s.txt' if tg=='base' else 'agents/weak/ec_'+tg+'_%s.txt'
    tot=[0]*len(T); n=0
    for f in ids:
        ov=[(float(m[1]),float(m[2])) for l in open(base%f,errors='ignore') for m in [re.match(r'\s+([\d.]+)s .*-> over ([-\d.]+)',l)] if m]
        r=[min([o for t,o in ov if t<=x] or [999]) for x in T]; n+=1; tot=[p+q for p,q in zip(tot,r)]; print(tg,f,r)
    print(tg,'mean at',T,[round(x/n,1) for x in tot])
