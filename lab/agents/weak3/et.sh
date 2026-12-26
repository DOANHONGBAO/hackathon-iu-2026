#!/bin/bash
# et.sh TAG SEC SEED "ENV=.. ENV=.." ids... : end stage only, saved blocks, 2 threads
cd /d/NCKH/HACKATHON-IU-2026; T=$1 S=$2 SD=$3 EV=$4; shift 4; mkdir -p agents/weak3/et
for f in "$@"; do o=agents/weak3/et/$T-$f-$SD
env CMPLOG=1 $EV ./agents/weak3/${EXE:-a.exe} data/extracted/ITHackathon-main/train/set_$f.json --mode ends --blocks agents/weak3/blk/$f.json --method pool --margins ${MG:--0.1} --time $S --threads ${TH:-2} --fast --seed $SD --out $o.json > $o.txt 2>&1; done
