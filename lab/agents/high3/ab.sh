#!/bin/bash
# ab.sh TAG EXE NB SECS SEED : hop from saved blocks, env passes through; two processes with one thread each
cd /d/NCKH/HACKATHON-IU-2026; T=$1 E=$2 NB=$3 S=$4 SD=$5; R=${R:-1}
export T E NB S SD R
echo "000522 000913 000568 000801 000870" | tr ' ' '\n' | xargs -P 2 -I{} bash -c './agents/high3/$E data/extracted/ITHackathon-main/train/set_{}.json --mode bench --blocks agents/high3/blk/{}.json.$R --nb $NB --secs $S --threads 1 --seed $SD --sym --fast --out agents/high3/res/x_{}_$T.json 2>&1 | grep -E "BENCH|panic" | sed "s/^/{} $SD /" ' > agents/high3/res/ab_${T}_$SD.txt
