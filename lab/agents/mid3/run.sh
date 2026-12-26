#!/bin/bash
# run.sh OUT BLKDIR "ids" NB HOP REPS SEED   (VARS from the environment); one after the other with 2 threads
cd /d/NCKH/HACKATHON-IU-2026; E=${EXE:-m.exe}; O=agents/mid3/res/$1; rm -f $O
for f in $3; do for b in agents/mid3/$2/${f}*; do
./agents/mid3/$E data/extracted/ITHackathon-main/train/set_$f.json --fast --mode vars --blocks $b --nb $4 --hop $5 --reps $6 --seed $7 --threads 2 --out agents/mid3/res/tmp_$1.json 2>&1 | grep -E "VAR|PRB|HOP|panic" | sed "s/^/$f /" >> $O; done; done
