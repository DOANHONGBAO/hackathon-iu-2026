#!/bin/bash
# blocks after the starts: starts.sh SEED ids...
cd /d/NCKH/HACKATHON-IU-2026; S=$1; shift
for f in "$@"; do SAVEBLK=agents/mid3/blk/${f}_s$S ./agents/mid3/m.exe data/extracted/ITHackathon-main/train/set_$f.json --mode periodic --sym --coarse 0,90,180,270 --compact --fast --race --ends --only0 --time 200 --threads 2 --seed $S --out agents/mid3/res/tmp.json 2>&1 | grep -oE 'stage1[^;]*' | sed "s/^/$f s$S /"; done
