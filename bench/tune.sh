#!/bin/bash
# tune.sh "c,f,d,noimp,strikes" time : block density on dev files (not used in the benchmark)
cd "$(dirname "$0")/../solver" || exit 1
exe=./target/release/rapxep
if [ -f "$exe.exe" ]; then exe="$exe.exe"; fi
T=../data/extracted/ITHackathon-main/train
for fk in 000004:1 000010:1 000020:2 000030:1 000040:1 000050:2; do TUNE=$1 $exe $T/set_${fk%:*}.json --mode block --k ${fk#*:} --time $2; done | awk -v c="$1" '{s=0;for(i=5;i<=12;i++)s+=$i;m+=s/8;b+=$12;t2+=($11+$12)/2;l=l" "$12}END{printf "%-18s mean %.2f best %.2f |%s\n",c,m/NR,b/NR,l}'
