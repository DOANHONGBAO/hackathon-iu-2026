#!/bin/bash
# starts only: HOPAT near the end, one thread; old and new build with default switches in turn, three at a time
cd /d/NCKH/HACKATHON-IU-2026; mkdir -p agents/high3/st
go() { IFS=. read f s a <<< "$1"; x=quick.exe; [ $a = base ] && x=base.exe; [ $a = quick ] && export QUICK=1
HOPAT=0.97 ./agents/high3/$x data/extracted/ITHackathon-main/train/set_$f.json --mode periodic --time 34 --threads 1 --seed $s --sym --coarse 0,90,180,270 --compact --fast --race --out agents/high3/st/$f.$s.$a.json > agents/high3/st/$f.$s.$a.txt 2>&1
echo "$f $s $a $(grep -oE 'stage1 k[0-9]+ [0-9.]+' agents/high3/st/$f.$s.$a.txt | head -1) $(grep -oE 'starts [0-9]+' agents/high3/st/$f.$s.$a.txt | tail -1) last $(grep -oE 'k[0-9]+ [0-9.]+%' agents/high3/st/$f.$s.$a.txt | awk '{print $2+0}' | sort -n | tail -1)" >> agents/high3/st.txt; }
export -f go
for s in $(seq 31 45); do for f in 000913 000522 000568 000870 000801; do echo $f.$s.base; echo $f.$s.newdef; done; done | xargs -P 3 -I{} bash -c 'go {}'
