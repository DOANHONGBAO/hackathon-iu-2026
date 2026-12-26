# compare a 40-file desktop run (work/v4/t8all_SEED.txt) with the old version (t8 + t8b, seed 1)
import re,sys,statistics as S
P=lambda f:{l[:6]:(int(re.search(r'n":(\d+)',l)[1]),float(re.search(r'util":([\d.]+)',l)[1])*100,float(re.search(r'best ([\d.]+)',l)[1]),'valid": true' in l) for l in open(f) if 'util' in l}
A={**P('work/v4/t8.txt'),**P('work/v4/t8b.txt')}; B=P(sys.argv[1]); F=[f for f in B if f in A]
print(len(F),'files, valid',sum(b[3] for b in B.values()),'sets',sum(A[f][0] for f in F),'->',sum(B[f][0] for f in F),'changed',[(f,A[f][0],B[f][0]) for f in F if A[f][0]!=B[f][0]])
for i,m in ((1,'score'),(2,'block')):
    d=[B[f][i]-A[f][i] for f in F]; print(m,'%.2f -> %.2f, diff %.2f +- %.2f'%(S.mean(A[f][i] for f in F),S.mean(B[f][i] for f in F),S.mean(d),S.stdev(d)/len(d)**.5 if len(d)>1 else 0))
