#!/bin/bash
# usual run against the built-in strips in rows on the files with the best promise
cd /d/NCKH/HACKATHON-IU-2026; rm -f work/v4/rows2.txt
one(){ p=data/extracted/ITHackathon-main/train/set_$1.json; o=work/v4/tryn/r2_$1_$2; x=; [ $2 = 1 ] && x="--rows 0.05"
./work/v4/v4p.exe $p --mode periodic --time 112 --threads 2 --seed 1 --sym --coarse 0,90,180,270 --compact --fast --race --ends $x --out $o.json > $o.txt 2> $o.err
echo "$1 rows=$2 $(grep -o '"n":[0-9]*' $o.txt) block $(grep -oE 'k[0-9]+ [0-9.]+%' $o.txt | awk '{print $2}' | tr -d % | sort -n | tail -1) $(grep -oE '[0-9]+ mm too long' $o.txt | tail -1) $(PYTHONUTF8=1 tools/venv/Scripts/python bench/validate.py $p $o.json | grep -oE '"(valid|n)": [a-z0-9]*' | tr '\n' ' ')" >> work/v4/rows2.txt; }
export -f one; xargs -P 4 -L1 bash -c 'one $0 $1' < work/v4/rows2.lst; sort work/v4/rows2.txt
