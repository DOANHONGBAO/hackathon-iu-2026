#!/bin/bash
# hopat.sh OUT SEED files...: when to stop new starts (HOPAT) and whether stalled blocks make room (TIRED), 292 s, 4 threads, 2 runs at a time
cd /d/NCKH/HACKATHON-IU-2026; export OUT=$1 SD=$2; shift 2
while [ ! -f work/v4/accept.done ]; do sleep 3; done
one(){ f=$1; v=$2; p=data/extracted/ITHackathon-main/train/set_$f.json; o=work/v4/tryn/ha_${f}_${v}_$SD; unset HOPAT TIRED
case $v in late) export HOPAT=0.5;; tired) export TIRED=6;; esac
./work/v4/v4q.exe $p --mode periodic --time 292 --threads 4 --seed $SD --sym --coarse 0,90,180,270 --compact --fast --race --ends --out $o.json > $o.txt 2> $o.err
echo "$f $v $(grep -o '"n":[0-9]*' $o.txt) best $(grep -oE 'k[0-9]+ [0-9.]+%' $o.txt | awk '{print $2}' | tr -d % | sort -n | tail -1) $(grep -oE 'starts [0-9]+' $o.txt | tail -1) $(PYTHONUTF8=1 tools/venv/Scripts/python bench/validate.py $p $o.json | grep -o '"valid": [a-z]*')" >> $OUT; }
export -f one; for f in "$@"; do for v in base late tired; do echo "$f $v"; done; done | xargs -P 2 -L1 bash -c 'one $0 $1'
cat $OUT
