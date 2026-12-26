"""outcomes of the tries by move: failed / came back to the same large layout / another layout, with times and gains"""
import sys,collections
D=collections.defaultdict(list)
for l in open(sys.argv[1]):
    t=l.split()
    if 'PRB' not in t: continue
    t=t[t.index('PRB'):]; k=(t[1],t[2])
    if t[3]=='fail': D[k].append(('fail',float(t[5]),0,0,0,0,0))
    else: D[k].append(('ok',float(t[5]),float(t[7]),float(t[9]),float(t[11]),float(t[13]),float(t[15]),float(t[17])))
nm={'0':'reinsert','1':'exchange','2':'flip'}
for k in sorted(D):
    v=D[k]; n=len(v); T=sum(x[1]+x[2] for x in v)
    print(nm.get(k[0],k[0]),'cut' if k[1]=='1' else '','n',n,'secs %.1f'%T)
    for name,f in [('failed',lambda x:x[0]=='fail'),('same (big<25)',lambda x:x[0]=='ok' and x[3]<25),('25-60',lambda x:x[0]=='ok' and 25<=x[3]<60),('other',lambda x:x[0]=='ok' and x[3]>=60)]:
        w=[x for x in v if f(x)]
        if w:
            s=sum(x[1]+x[2] for x in w)
            ok=w[0][0]=='ok'
            print('   %-14s %4.0f%% of tries %4.0f%% of time'%(name,100*len(w)/n,100*s/T),('new best %d (%.1f%%), accepted %.0f%%, |dw|<.005%%: %.0f%%, median dw %.2f%%, end moved<5 mm %.0f%%'%(sum(x[6]<-.0005 for x in w),100*sum(x[6]<-.0005 for x in w)/len(w),100*sum(x[5]<.1 for x in w)/len(w),100*sum(abs(x[5])<.005 for x in w)/len(w),sorted(x[5] for x in w)[len(w)//2],100*sum(x[7]<5 for x in w)/len(w))) if ok else '')
