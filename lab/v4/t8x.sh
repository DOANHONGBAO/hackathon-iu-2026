#!/bin/bash
# t8x.sh SEED: as t8all.sh, with earlier hopping, shorter ends, tired blocks make room and easy cuts preferred (v4k.exe)
cd /d/NCKH/HACKATHON-IU-2026; export PYTHONUTF8=1 BIG=0.12,0.78,1 PAT=10 SZLO=0.02 SZHI=0.1 BIGMV=0.7 EDGE=1 SIMPL=0.0002 VAC=0.3 VACLP=1 HOPAT=0.12 SP1=0.5 TEND=0.15 TIRED=8 CUTW=0.1; S=$1; O=work/v4/t8x_$S; mkdir -p $O
for i in $(paste -d " " <(tr -d "\r" < bench/files20.txt | tr " " "\n" | grep .) <(tr -d "\r" < bench/files20b.txt | tr " " "\n" | grep .)); do
  grep -q "^$i " $O.txt 2>/dev/null && continue
  p=data/extracted/ITHackathon-main/train/set_$i.json
  ./work/v4/v4k.exe $p --mode periodic --time 292 --threads 8 --seed $S --sym --coarse 0,90,180,270 --compact --fast --race --ends --out $O/$i.json > $O/$i.txt 2> $O/$i.err
  echo "$i $(grep -oE '"(n|util)":[0-9.]*' $O/$i.txt | tr "\n" " ") best $(grep -oE "k[0-9]+ [0-9.]+%" $O/$i.txt | awk "{print \$2}" | sort -n | tail -1) $(tools/venv/Scripts/python bench/validate.py $p $O/$i.json | grep -oE '"valid": [a-z]*')" >> $O.txt
done
