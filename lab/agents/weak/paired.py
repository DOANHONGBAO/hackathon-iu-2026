import re,statistics as st
ids='000113 000257 000438 000526 000577 000586 000588 000924'.split()
def r(p,x):
    ov=[(float(m[1]),float(m[2])) for l in open(p,errors='ignore') for m in [re.match(r'\s+([\d.]+)s .*-> over ([-\d.]+)',l)] if m]
    return min(o for t,o in ov if t<=x)
for a,b in ((10,10),(20,20),(30,30),(60,30),(90,30)):
    d=[r(f'work/v4/ec_base_set_{i}.txt',a)-r(f'agents/weak/ec_p8_{i}.txt',b) for i in ids]
    print(f'base at {a} s minus new at {b} s:',[round(x,1) for x in d],'mean %.1f +- %.1f'%(st.mean(d),st.stdev(d)/8**.5))
