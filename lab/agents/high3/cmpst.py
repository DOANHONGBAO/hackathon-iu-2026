import re,statistics as S
D={}
for l in open('st.txt'):
    m=re.match(r'(\d+) (\d+) (\w+) stage1 k\d+ ([\d.]+) starts (\d+) last ([\d.]+)',l)
    if m: D[m[1],m[2],m[3]]=(float(m[4]),int(m[5]),float(m[6]))
k=[x[:2] for x in D if x[2]=='newdef' and x[:2]+('base',) in D]
for i,n in enumerate(('stage1 (~10 s)','starts','best after 34 s')):
    d=[D[x+('newdef',)][i]-D[x+('base',)][i] for x in k]
    print(n,'n',len(d),'base %.2f'%S.mean(D[x+('base',)][i] for x in k),'diff %+.3f +- %.3f'%(S.mean(d),S.stdev(d)/len(d)**.5),'equal',sum(abs(v)<.011 for v in d),'better',sum(v>=.011 for v in d),'worse',sum(v<=-.011 for v in d))
