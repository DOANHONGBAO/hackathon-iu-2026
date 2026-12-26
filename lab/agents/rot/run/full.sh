#!/bin/bash
# full.sh TAG EXE TIME SEED "FILES" FLAGS... : one 2-thread run per file, validated
cd /d/NCKH/HACKATHON-IU-2026; T=$1; X=$2; S=$3; SD=$4; FS=$5; shift 5
for f in $FS; do O=agents/rot/run/out_${T}_${f}_$SD.json
R=$(CMPLOG=1 agents/rot/run/$X data/btcmix100/btc_$f.json --mode periodic --time $S --threads 2 --seed $SD --out $O "$@" 2>agents/rot/run/err_${T}_${f}_$SD.txt | tail -1)
V=$(PYTHONUTF8=1 tools/venv/Scripts/python bench/validate.py data/btcmix100/btc_$f.json $O | tr -d '\n' | cut -c1-120)
echo "$T|$R|$V" >> agents/rot/run/$T.log; done
