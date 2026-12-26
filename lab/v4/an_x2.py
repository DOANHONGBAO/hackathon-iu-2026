# double computing time (584 s) against 292 s (t8all_1, t8all_2), same files
import re,os,statistics as S,sys
def rd(p): return {l.split()[0]:(int(re.search(r'"n":(\d+)',l)[1]),100*float(re.search(r'"util":([\d.]+)',l)[1]),float(re.search(r'best ([\d.]+)%',l)[1]),'true' in l) for l in open(p) if '"n"' in l}
A=[rd(f'work/v4/t8all_{s}.txt') for s in (1,2)]
for p in sys.argv[1:]:
    X=rd(p); K=list(X); d=[X[f][1]-(A[0][f][1]+A[1][f][1])/2 for f in K]; b=[X[f][2]-(A[0][f][2]+A[1][f][2])/2 for f in K]; e=len(K)**.5
    print(f'{p}: {len(K)} files, valid {sum(X[f][3] for f in K)}, score {S.mean(X[f][1] for f in K):.2f} against {S.mean(A[0][f][1] for f in K):.2f} / {S.mean(A[1][f][1] for f in K):.2f}, sets {sum(X[f][0] for f in K)} against {sum(A[0][f][0] for f in K)} / {sum(A[1][f][0] for f in K)}, diff {S.mean(d):+.2f} +- {S.stdev(d)/e:.2f}, block {S.mean(b):+.2f} +- {S.stdev(b)/e:.2f}')
