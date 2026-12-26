#!/bin/bash
# the version of the 86.53 % run on twenty other random files, one file at a time with 8 threads; begins when the test before it has finished
cd /d/NCKH/HACKATHON-IU-2026; mkdir -p work/v4/t8b; while [ $(wc -l < work/v4/hopat.txt) -lt 24 ]; do sleep 5; done
for f in $(cat bench/files20b.txt); do p=data/extracted/ITHackathon-main/train/set_$f.json; o=work/v4/t8b/$f
./work/v4/v4m8.exe $p --mode periodic --time 292 --threads 8 --seed 1 --sym --coarse 0,90,180,270 --compact --fast --race --ends --out $o.json > $o.txt 2> $o.err
echo "$f $(grep -oE '"(n|util)":[0-9.]*' $o.txt | tr '\n' ' ') best $(grep -oE 'k[0-9]+ [0-9.]+%' $o.txt | awk '{print $2}' | sort -n | tail -1) $(PYTHONUTF8=1 tools/venv/Scripts/python bench/validate.py $p $o.json | grep -o '"valid": [a-z]*')" >> work/v4/t8b.txt; done; cat work/v4/t8b.txt
