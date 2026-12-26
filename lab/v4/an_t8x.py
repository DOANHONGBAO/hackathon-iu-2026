# the 40-file runs of the combined changes (t8x_S) against the earlier version (t8all_1, t8all_2), file by file
import re,os,statistics as S
def rd(p): return {l.split()[0]:(int(re.search(r'"n":(\d+)',l)[1]),100*float(re.search(r'"util":([\d.]+)',l)[1]),float(re.search(r'best ([\d.]+)%',l)[1]),'true' in l) for l in open(p) if '"n"' in l}
A=[rd(f'work/v4/t8all_{s}.txt') for s in (1,2)]
for s in (1,2,3):
    p=f'work/v4/t8x_{s}.txt'
    if not os.path.exists(p): continue
    X=rd(p); K=[f for f in X if all(f in a for a in A)]
    if len(K)<2: continue
    d=[X[f][1]-(A[0][f][1]+A[1][f][1])/2 for f in K]; b=[X[f][2]-(A[0][f][2]+A[1][f][2])/2 for f in K]
    print(f'seed {s}: {len(K)} files, valid {sum(X[f][3] for f in K)}; score {S.mean(X[f][1] for f in K):.2f} against {S.mean(A[0][f][1] for f in K):.2f} / {S.mean(A[1][f][1] for f in K):.2f}; sets {sum(X[f][0] for f in K)} against {sum(A[0][f][0] for f in K)} / {sum(A[1][f][0] for f in K)}; difference {S.mean(d):+.2f} +- {S.stdev(d)/len(d)**.5:.2f}, block {S.mean(b):+.2f} +- {S.stdev(b)/len(b)**.5:.2f}')
    print('  changed:',', '.join(f'{f} {A[0][f][0]}/{A[1][f][0]}->{X[f][0]}' for f in K if X[f][0]!=A[0][f][0] or X[f][0]!=A[1][f][0]))
