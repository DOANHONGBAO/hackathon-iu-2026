#!/bin/bash
cd /d/NCKH/HACKATHON-IU-2026; export CD2=1 LPP=60 CUT=1 HSMP=20,20,2
echo "000522 000913 000568 000801 000870" | tr ' ' '\n' | xargs -P 2 -I{} bash -c './agents/high3/new6.exe data/extracted/ITHackathon-main/train/set_{}.json --mode bench --blocks agents/high3/blk/{}.json.3 --nb 3 --secs 55 --threads 1 --seed 77 --sym --fast --save agents/high3/blk/{}.json.9 --out agents/high3/res/y_{}.json 2>&1 | grep BENCH | sed "s/^/{} /"'
