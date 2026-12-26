#!/bin/bash
# hop settings in 5 s slices on finished blocks, two threads in total: accept2.sh SEED
cd /d/NCKH/HACKATHON-IU-2026; O=work/v4/accept2_$1.txt; rm -f $O
for i in 000924 000113 000257 000588 000577 000438 000526 000586; do ./work/v4/v4acc.exe data/extracted/ITHackathon-main/train/set_$i.json --mode accept --blocks work/v4/blk2/set_$i.json --nb 2 --hop 30 --threads 2 --seed $1 --out work/v4/tryn/acc2.json 2>&1 | grep -E "ACC|panic" | sed "s/^/$i /" >> $O; done
python - $O <<'P'
import statistics as S,sys
R=[[float(x) for x in l.split()[2:]] for l in open(sys.argv[1]) if 'ACC' in l]
print(len(R),'blocks')
for i,n in enumerate(['base','pat7','narrow','pat7 narrow','pat5','pat5 hi.005 r.01'],1): d=[r[i]-r[1] for r in R]; print(n,'gain %.3f minus base %.3f +- %.3f'%(S.mean(r[i]-r[0] for r in R),S.mean(d),S.stdev(d)/len(d)**.5))
P
