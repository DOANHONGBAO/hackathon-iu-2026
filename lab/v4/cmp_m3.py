import re
def rd(p):
    d={}
    for l in open(p):
        m=re.search(r'^(\d{6}).*?"n":(\d+).*?"util":([\d.]+)',l); b=re.search(r'best ([\d.]+)',l)
        if m: d[m[1]]=(int(m[2]),100*float(m[3]),float(b[1]) if b else 0,'"valid": true' in l)
    return d
A=[rd(p) for p in ('t8m3_1.txt','t8all_1.txt','t8all_2.txt')]; F=list(A[0])
for f in F: print(f,*[(a[f][0],round(a[f][1],2),a[f][2]) if f in a else None for a in A],A[0][f][3])
G=[f for f in F if all(f in a for a in A)]
for a in A: print(len(G),'files',round(sum(a[f][1] for f in G)/len(G),2),sum(a[f][0] for f in G),'block',round(sum(a[f][2] for f in G)/len(G),2))
