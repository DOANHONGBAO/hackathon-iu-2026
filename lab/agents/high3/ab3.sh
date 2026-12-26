#!/bin/bash
# ab3.sh ROUND SECS SEED : base / quick / quick with caps, arms one after the other per file, two files at a time
cd /d/NCKH/HACKATHON-IU-2026; export R=$1 S=$2 SD=$3
run() { f=$1; go() { ./agents/high3/$1 data/extracted/ITHackathon-main/train/set_$f.json --mode bench --blocks agents/high3/blk/$f.json.$R --nb 3 --secs $S --threads 1 --seed $SD --sym --fast --out agents/high3/res/z_$f.json 2>&1 | grep -E "BENCH|panic" | sed "s/^/$f $SD.$R /" >> agents/high3/res/ab_$2_9.txt; }
go base.exe b3; export CD2=1 LPP=60 CUT=1 HSMP=20,20,2 FIRST=1; go new7.exe q3; HCAP=20,20 HDBL=0.3 go new7.exe qc3; }
export -f run
echo "000522 000913 000568 000801 000870" | tr ' ' '\n' | xargs -P 2 -I{} bash -c 'run {}'
