#!/bin/bash
# rowcmp.sh EXE SEC THREADS PAR OUT < lines "file n" : the usual run against strips in rows
cd /d/NCKH/HACKATHON-IU-2026; export X=$1 S=$2 T=$3 OUT=$5 PYTHONUTF8=1; P=$4
one(){ if [ $2 = 0 ]; then p=data/extracted/ITHackathon-main/train/set_$1.json; o=work/v4/tryn/rn_$1; $X $p --mode periodic --time $S --threads $T --seed 1 --sym --coarse 0,90,180,270 --compact --fast --race --ends --out $o.json > $o.txt 2> $o.err
echo "$1 usual $(grep -o '"n":[0-9]*' $o.txt) block $(grep -oE 'k[0-9]+ [0-9.]+%' $o.txt | awk '{print $2}' | sort -n | tail -1) $(tools/venv/Scripts/python bench/validate.py $p $o.json | grep -o '"valid": [a-z]*')" >> $OUT
else echo "$1 rows for $2: $(tools/venv/Scripts/python work/v4/rowtry.py $X $1 $2 $S $T 1 2>&1 | tr '\n' ' ')" >> $OUT; fi; }
export -f one; xargs -P $P -L1 bash -c 'one $0 $1'
