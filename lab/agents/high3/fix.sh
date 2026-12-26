#!/bin/bash
# fix.sh TAG EXE TRIES SEED [ROUND] : independent tries from fixed blocks, two processes with one thread each
cd /d/NCKH/HACKATHON-IU-2026; export X T=$1 E=$2 N=$3 SD=$4 R=${5:-1} FIXED=1
echo "000522 000913 000568 000801 000870" | tr ' ' '\n' | xargs -P 2 -I{} bash -c './agents/high3/$E data/extracted/ITHackathon-main/train/set_{}.json --mode bench --blocks agents/high3/blk/{}.json.$R --nb 3 --tries $N --threads 1 --seed $SD --sym --fast $X --out agents/high3/res/x_{}_$T.json 2>&1 | grep -E "^FIX|^T |panic" | sed "s/^/{} $SD /" ' > agents/high3/res/fxtmp_$T.txt; grep -v " T " agents/high3/res/fxtmp_$T.txt >> agents/high3/res/fx_$T.txt; grep " T " agents/high3/res/fxtmp_$T.txt >> agents/high3/res/tr_$T.txt
