#!/bin/bash
# per.sh OUT TIME SEED files... : old and new solver one after the other, 2 threads each, validated
cd /d/NCKH/HACKATHON-IU-2026; OUT=agents/speed/$1; T=$2; S=$3; shift 3
B="--sym --coarse 0,90,180,270 --compact"
for f in "$@"; do F=data/extracted/ITHackathon-main/train/set_$f.json; [ -f $F ] || F=data/btcmix100/$f.json
 for v in old new; do
  if [ $v = old ]; then E=base0.exe; X="$B"; else E=${NEW:-f5.exe}; X="$B ${FL:---fast --poles 20,10,8}"; fi
  O=agents/speed/per_${v}_$f.json
  R=$(agents/speed/$E $F --mode periodic --time $T --threads 2 --seed $S --out $O $X 2>/dev/null)
  V=$(PYTHONUTF8=1 tools/venv/Scripts/python bench/validate.py $F $O | tr -d '\n' | cut -c1-150)
  echo "$v $R CHECK $V" >> $OUT
 done; done
