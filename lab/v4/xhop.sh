#!/bin/bash
# crossing the two densest starts against refining the densest one, 60 s and one thread each, two repeats: 36 files, 4 at a time
cd /d/NCKH/HACKATHON-IU-2026; rm -f work/v4/xhop_*.log
ls work/v4/x28 | grep -oE '[0-9]{6}' | xargs -P 4 -I{} bash -c './agents/mid3/m6.exe data/extracted/ITHackathon-main/train/set_{}.json --mode xhop --coarse 0,90,180,270 --blocks work/v4/x28/{}.json --hop 60 --reps 2 --threads 2 --seed 1 --out work/v4/tryn/x_{}.json 2>&1 | grep -E "XHOP|panic" | sed "s/^/{} /" > work/v4/xhop_{}.log'
cat work/v4/xhop_*.log > work/v4/xhop.txt
python - <<'P'
import statistics as S,collections as C
D=C.defaultdict(list); n=k=0
for l in open('work/v4/xhop.txt'):
    a=l.split()
    if 'XHOP' not in l: print(l.strip()); continue
    D[a[0]].append((float(a[4]),float(a[7]),float(a[9]))); n+=int(a[11]); k+=int(a[13])
d=[S.mean(c-h for _,h,c in v) for v in D.values()]; al=[c-h for v in D.values() for _,h,c in v]
print(len(D),'files; refining gains %.2f, crossing %.2f; crossing minus refining %.3f +- %.3f'%(S.mean(h-p for v in D.values() for p,h,_ in v),S.mean(c-p for v in D.values() for p,_,c in v),S.mean(d),S.stdev(d)/len(d)**.5),'| better',sum(x>.05 for x in al),'worse',sum(x<-.05 for x in al),'same',sum(abs(x)<=.05 for x in al),'| tries',n,'useful children',k)
print('best of both arms minus refining: %.3f'%S.mean(max(c-h,0) for v in D.values() for _,h,c in v))
P
