#!/bin/bash
# full.sh SEC SEED ids... : whole pipeline, 2 threads, old (O) and new (N) settings one after the other
cd /d/NCKH/HACKATHON-IU-2026; S=$1 SD=$2; shift 2; mkdir -p agents/weak3/full; export PYTHONUTF8=1
for f in "$@"; do for a in ${ARMS:-O N}; do p=data/extracted/ITHackathon-main/train/set_$f.json; o=agents/weak3/full/${OUTT:-}$a-$f-$SD
case $a in O) EV="VAC=0";; N) EV="EDGE=1 SIMPL=0.0002 VAC=0.3 VACLP=1";; esac
env CMPLOG=1 $EV ./agents/weak3/${EXE:-c.exe} $p --mode periodic --time $S --threads ${TH:-2} --seed $SD --sym --coarse 0,90,180,270 --compact --fast --race --ends --out $o.json > $o.txt 2> $o.err
echo "$f $SD $a $(grep -oE '"(n|util)":[0-9.]*' $o.txt | tr '\n' ' ') best $(grep -oE 'k[0-9]+ [0-9.]+%' $o.txt | awk '{print $2}' | sort -n | tail -1) $(grep -oE 'starts [0-9]+' $o.txt | tail -1) $(grep -oE 'hops [0-9]+ gained [0-9]+' $o.txt | tail -1) $(tools/venv/Scripts/python bench/validate.py $p $o.json | grep -oE '"(valid|mingap)": [a-z0-9.]*' | tr '\n' ' ') $(grep -oE 'spare [-0-9.]+%|[0-9.-]+ mm too long' $o.txt | tr '\n' ',')" >> agents/weak3/full${OUTT:-}.txt; done; done
