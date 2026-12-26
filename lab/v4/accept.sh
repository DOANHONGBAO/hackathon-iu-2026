#!/bin/bash
cd /d/NCKH/HACKATHON-IU-2026; rm -f work/v4/accept.txt
ls work/v4/blk2 | grep -oE '[0-9]{6}' | xargs -P 4 -I{} bash -c './work/v4/v4q.exe data/extracted/ITHackathon-main/train/set_{}.json --mode accept --blocks work/v4/blk2/set_{}.json --nb 2 --hop 40 --threads 2 --seed 1 --out work/v4/tryn/acc_{}.json 2>&1 | grep -E "ACC|panic" | sed "s/^/{} /" >> work/v4/accept.txt'
sort work/v4/accept.txt
python - <<'P'
import statistics as S
R=[[float(x) for x in l.split()[2:]] for l in open('work/v4/accept.txt') if 'ACC' in l]
print(len(R),'blocks; gain over the start:',[round(S.mean(r[i]-r[0] for r in R),3) for i in range(1,len(R[0]))])
for i in range(2,len(R[0])): d=[r[i]-r[1] for r in R]; print('variant',i-1,'minus slices %.3f +- %.3f'%(S.mean(d),S.stdev(d)/len(d)**.5))
P
