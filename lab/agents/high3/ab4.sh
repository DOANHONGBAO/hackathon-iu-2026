#!/bin/bash
# ab4.sh ROUND SECS SEED NB : base / quick without caps / quick, 15 s each, arms one after the other per file
cd /d/NCKH/HACKATHON-IU-2026; export R=$1 S=$2 SD=$3 NB=$4
run() { f=${1%.*}; SD=${1#*.}; go() { ./agents/high3/$1 data/extracted/ITHackathon-main/train/set_$f.json --mode bench --blocks agents/high3/blk/$f.json.$R --nb $NB --secs $S --threads 1 --seed $SD --sym --fast --out agents/high3/res/z_$f.json 2>&1 | grep -E "BENCH|panic" | sed "s/^/$f $SD.$R /" >> agents/high3/res/ab_$2_9.txt; }
go base.exe b4; QUICK=1 HCAP=1e9,1e9 go quick.exe q4; QUICK=1 go quick.exe qc4; }
export -f run
for s in $SD; do for f in 000522 000913 000568 000801 000870; do echo $f.$s; done; done | xargs -P 2 -I{} bash -c "run {}"
