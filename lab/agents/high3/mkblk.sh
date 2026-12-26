#!/bin/bash
# blocks of the realistic files after a short run (2 threads, 80 s): saved after every round
cd /d/NCKH/HACKATHON-IU-2026
for f in 000522 000913 000568 000801 000870; do
NOGLOB=1 SAVEBLK=agents/high3/blk/$f.json ./agents/high3/${EXE:-a.exe} data/extracted/ITHackathon-main/train/set_$f.json --mode periodic --time 80 --threads 2 --seed 11 --sym --coarse 0,90,180,270 --compact --fast --race --saveall --out agents/high3/res/mk_$f.json > agents/high3/res/mk_$f.txt 2>&1
done
