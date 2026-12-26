import re,statistics as st
D={}
for l in open('full.txt'):
    m=re.match(r'(\d+) (\d+) (\w+) "n":(\d+) "util":([\d.]+)\s+best ([\d.]+)% "valid": (\w+)',l)
    if not m: print('unparsed',l); continue
    f,s,a,n,u,b,v=m.groups(); D[f,s,a]=(int(n),float(u)*100,float(b),v)
k=sorted({x[:2] for x in D if x[:2]+('quick',) in D and x[:2]+('base',) in D})
for x in k: print(*x,'base',D[x+('base',)],'quick',D[x+('quick',)])
for i,t in ((2,'best block'),(0,'sets'),(1,'util')):
    d=[D[x+('quick',)][i]-D[x+('base',)][i] for x in k]
    print(t,'n',len(d),'diff %+.3f'%st.mean(d),'+- %.3f'%(st.stdev(d)/len(d)**.5 if len(d)>1 else 0),'wins',sum(v>1e-9 for v in d),'losses',sum(v<-1e-9 for v in d))
print('all valid',all(v[3]=='true' for v in D.values()),len(D))
