# estimate of a second race from the logs: leader i kept at time T, an independent run j of the same file supplies the new race
import re,random,statistics as S,collections as C
from an1 import rows,ev,HI
random.seed(1)
G=C.defaultdict(list)
for r in rows:
    if r[5]['sec']<270: continue
    cur=[(t,max(float(x) for x in re.findall(r'k\d+ ([\d.]+)%',s))) for t,s in ev(r[5]['log']) if s.startswith(('round','stage1'))]
    if len(cur)<6 or cur[0][0]<70 or cur[0][0]>110: continue
    G[r[4],r[2]].append((r[0],r[1],r[3],cur))
print('runs',sum(map(len,G.values())),'files',len(G))
def at(c,t):
    v=c[0][1]
    for a,b in c:
        if a<=t: v=b
    return v
for th in (4,8):
  Q={k:v for k,v in G.items() if k[0]==th and len(v)>=4}
  if not Q: continue
  for hi in (0,1):
    q={k:v for k,v in Q.items() if (k[1] in HI) or not hi}
    if not q: continue
    print('log group',th,'HIGH only' if hi else 'all','files',len(q),'runs',sum(map(len,q.values())))
    for T in (150,175,200,225):
      for r in (20,30,45):
        h=290-T-r
        if h<25: continue
        for gate in (None,40):
            per=[];sh=[]
            for k,v in q.items():
                d=[];n=0
                for i in v:
                    c=i[3]; end=c[-1][1]; a=at(c,T); n+=1
                    if gate and a-at(c,T-gate)>.02: d.append(0); continue   # not dry: go on as today
                    sh.append(1)
                    o=[max(a,at(j[3],j[3][0][0]+h)-pen)-end for j in v if j is not i and (j[0],j[2])!=(i[0],i[2]) for pen in (0.22*(1.0 if r<=20 else .7 if r<=30 else .4),)]
                    if o: d.append(S.mean(o))
                per.append(S.mean(d))
            print('  T %d race %d hop %d gate %s  used %.2f  gain %+.3f +- %.3f (files better %d/%d)'%(T,r,h,gate,len(sh)/sum(map(len,q.values())),S.mean(per),S.stdev(per)/len(per)**.5,sum(x>0 for x in per),len(per)))
print('--- upper bound: the current lines lose no time at all; and dry for 60 s / best case by oracle')
q={k:v for k,v in G.items() if k[0]==4 and len(v)>=4}
for sel in ('all','HIGH','other'):
  for T,r in ((150,30),(175,30),(200,30),(200,20),(225,20)):
    h=290-T-r
    for gate in (40,60):
      a1=[];a2=[];used=[]
      for k,v in q.items():
        if sel!='all' and (k[1] in HI)!=(sel=='HIGH'): continue
        x=[];y=[]
        for i in v:
            c=i[3]; end=c[-1][1]; a=at(c,T)
            dry=T-gate>=c[0][0] and a-at(c,T-gate)<=.02; used.append(dry)
            if not dry: x.append(0);y.append(0);continue
            o=[at(j[3],j[3][0][0]+h) for j in v if j is not i and (j[0],j[2])!=(i[0],i[2])]
            if o: x.append(S.mean(max(end,b)-end for b in o)); y.append(S.mean(max(a,b)-end for b in o))
        a1.append(S.mean(x));a2.append(S.mean(y))
      print(sel,'T',T,'race',r,'dry',gate,'share %.2f'%S.mean(used),'free race %+.3f +- %.3f'%(S.mean(a1),S.stdev(a1)/len(a1)**.5),'| real trade %+.3f +- %.3f'%(S.mean(a2),S.stdev(a2)/len(a2)**.5),'| per dry run: free %+.3f trade %+.3f'%(S.mean(a1)/max(S.mean(used),.01),S.mean(a2)/max(S.mean(used),.01)))
print('gain of the leader after T:',{T:round(S.mean(i[3][-1][1]-at(i[3],T) for v in q.values() for i in v),3) for T in (150,175,200,225,250)}, 'after dry for 40 s:',{T:round(S.mean([i[3][-1][1]-at(i[3],T) for v in q.values() for i in v if at(i[3],T)-at(i[3],T-40)<=.02 and T-40>=i[3][0][0]] or [0]),3) for T in (150,175,200,225)})
print('spread of the final density between runs of a file: sd %.2f'%S.mean(S.stdev(i[3][-1][1] for i in v) for v in q.values()))
