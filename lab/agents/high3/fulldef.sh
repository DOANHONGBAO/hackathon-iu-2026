#!/bin/bash
# full.sh TIME "files" "seeds" : whole runs, 2 threads, baseline and QUICK=1 in turn
cd /d/NCKH/HACKATHON-IU-2026; mkdir -p agents/high3/full
for s in $3; do for f in $2; do for a in newdef; do
o=agents/high3/full/${f}_${s}_$a; p=data/extracted/ITHackathon-main/train/set_$f.json
if [ $a = quick ]; then export QUICK=1; else unset QUICK; fi
./agents/high3/quick.exe $p --mode periodic --time $1 --threads 2 --seed $s --sym --coarse 0,90,180,270 --compact --fast --race --ends --out $o.json > $o.txt 2> $o.err
echo "$f $s $a $(grep -oE '"(n|util)":[0-9.]*' $o.txt | tr '\n' ' ') best $(grep -oE 'k[0-9]+ [0-9.]+%' $o.txt | awk '{print $2}' | sort -n | tail -1) $(PYTHONUTF8=1 tools/venv/Scripts/python bench/validate.py $p $o.json | grep -o '"valid": [a-z]*') $(grep -o 'starts [0-9]* levels [^h]*hops [0-9]*' $o.txt | tail -1)" >> agents/high3/fulldef.txt
done; done; done
