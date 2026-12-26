import re
P=lambda f:{l[:6]:(int(re.search(r'n":(\d+)',l)[1]),float(re.search(r'util":([\d.]+)',l)[1])*100,float(re.search(r'best ([\d.]+)',l)[1])) for l in open(f)}
R='D:/NCKH/HACKATHON-IU-2026/work/v4/'; A={**P(R+'t8.txt'),**P(R+'t8b.txt')}
for f,(n,u,b) in sorted(A.items(),key=lambda x:x[1][1]): print(f,n,'sets, score %.2f, block %.2f, one set %.2f, block lacks %.2f'%(u,b,u/n,(n+1)*u/n-b))
