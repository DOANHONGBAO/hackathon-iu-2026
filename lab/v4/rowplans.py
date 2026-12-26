import json
g=[]
for l in open('work/v4/rowplan_rs.txt'):
    f,j=l.split(' ',1); d=json.loads(j) if j.strip() else None; g.append((d['gain'] if d else 0,f[4:10],d))
g.sort(key=lambda x:-x[0]); print(len(g),'files; gain at least .05 .1 .2 .3 .5 1:',[sum(x[0]>=t for x in g) for t in (.05,.1,.2,.3,.5,1)])
F20=open('bench/files20.txt').read().split()
for i,x in enumerate(g):
    if i<14 or x[1] in F20 and x[0]>-.2: print(round(x[0],2),x[1],x[2])
