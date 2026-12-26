#!/bin/bash
# more.sh EXE SEC NB THREADS SEED files...: go on from finished blocks three ways (same block, two copies, symmetry given up)
cd /d/NCKH/HACKATHON-IU-2026; X=$1; S=$2; NB=$3; T=$4; SD=$5; shift 5
for f in "$@"; do $X data/extracted/ITHackathon-main/train/set_$f.json --mode more --blocks work/v4/blk2/set_$f.json --nb $NB --hop $S --threads $T --seed $SD --out work/v4/x_$f.json 2>&1 | grep -E "HOPT|panic|rror" | sed "s/^/$f /" & done; wait
