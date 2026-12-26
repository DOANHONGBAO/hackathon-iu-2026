#!/bin/bash
# ks.sh EXE SEC PAR OUT "variant variant" files... : best block density and sets for several block-size lists (one job = 2 threads)
cd /d/NCKH/HACKATHON-IU-2026; export X=$1 S=$2 OUT=$4; P=$3; V=$5; shift 5
one(){ f=$1; v=$2; o=work/v4/tryn/ks_${f}_${v//,/}; p=data/extracted/ITHackathon-main/train/set_$f.json
KS=$v $X $p --mode periodic --time $S --threads 2 --seed ${SEED:-1} --sym --coarse 0,90,180,270 --compact --fast --race --ends --out $o.json > $o.txt 2> $o.err
echo "$f $v $(grep -o '"n":[0-9]*' $o.txt) best $(grep -oE 'k[0-9]+ [0-9.]+%' $o.txt | tr -d 'k%' | sort -n -k2 | tail -1) $(tools/venv/Scripts/python bench/validate.py $p $o.json | grep -o '"valid": [a-z]*')" >> $OUT; }
export -f one; for f in "$@"; do for v in $V; do echo "$f $v"; done; done | xargs -P $P -L1 bash -c 'one $0 $1'
