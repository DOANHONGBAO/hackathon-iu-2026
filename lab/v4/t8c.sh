#!/bin/bash
# files20 once more with 8 threads and seed 1: large pieces first in all symmetric starts, hopeless tries given up early
cd /d/NCKH/HACKATHON-IU-2026; mkdir -p work/v4/t8c; rm -f work/v4/t8c.txt; export BIG=0.12,0.78,1 LMAX=1.5 EMAX=4
for f in $(cat bench/files20.txt); do p=data/extracted/ITHackathon-main/train/set_$f.json; o=work/v4/t8c/$f
./work/v4/v4y.exe $p --mode periodic --time 292 --threads 8 --seed 1 --sym --coarse 0,90,180,270 --compact --fast --race --ends --out $o.json > $o.txt 2> $o.err
echo "$f $(grep -oE '"(n|util)":[0-9.]*' $o.txt | tr '\n' ' ') best $(grep -oE 'k[0-9]+ [0-9.]+%' $o.txt | awk '{print $2}' | sort -n | tail -1) $(PYTHONUTF8=1 tools/venv/Scripts/python bench/validate.py $p $o.json | grep -o '"valid": [a-z]*')" >> work/v4/t8c.txt; done; cat work/v4/t8c.txt
