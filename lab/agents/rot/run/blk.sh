#!/bin/bash
# blk.sh OUT TIME K "FILES" "SEEDS" ARMS... : arm = "name:exe:flags"; arms interleaved, 2 blocks per call
cd /d/NCKH/HACKATHON-IU-2026; O=agents/rot/run/$1; S=$2; K=$3; FS=$4; SS=$5; shift 5
for sd in $SS; do for f in $FS; do for a in "$@"; do IFS=: read n x fl <<< "$a"
R=$(agents/rot/run/$x data/btcmix100/btc_$f.json --mode block --k $K --time $S --threads 2 --seed $sd --out agents/rot/run/tmp.json $fl 2>>$O.err | tail -1)
echo "$n $f $sd $R" >> $O; done; done; done
