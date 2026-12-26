#!/bin/bash
# t8old.sh SEED: 40 files, 8 threads, 292 s, the old version (v4m8), other seeds
cd /d/NCKH/HACKATHON-IU-2026; export PYTHONUTF8=1; S=$1; O=work/v4/t8old_$S; mkdir -p $O
for i in $(paste -d " " <(tr -d "\r" < bench/files20.txt | tr " " "\n" | grep .) <(tr -d "\r" < bench/files20b.txt | tr " " "\n" | grep .)); do
  grep -q "^$i " $O.txt 2>/dev/null && continue
  p=data/extracted/ITHackathon-main/train/set_$i.json
  ./work/v4/v4m8.exe $p --mode periodic --time 292 --threads 8 --seed $S --sym --coarse 0,90,180,270 --compact --fast --race --ends --out $O/$i.json > $O/$i.txt 2> $O/$i.err
  echo "$i $(grep -oE '"(n|util)":[0-9.]*' $O/$i.txt | tr "\n" " ") best $(grep -oE "k[0-9]+ [0-9.]+%" $O/$i.txt | awk "{print \$2}" | sort -n | tail -1) $(tools/venv/Scripts/python bench/validate.py $p $O/$i.json | grep -oE '"valid": [a-z]*')" >> $O.txt
done
