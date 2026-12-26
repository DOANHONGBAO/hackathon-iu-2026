#!/bin/bash
# tired.sh EXE SEC THREADS PAR OUT "seeds" "values" files... : effect of letting stalled blocks make room (TIRED)
cd /d/NCKH/HACKATHON-IU-2026; export X=$1 S=$2 T=$3 OUT=$5; P=$4; SD=$6; V=$7; shift 7
one(){ f=$1; v=$2; s=$3; o=work/v4/tryn/ti_${f}_${v}_$s; p=data/extracted/ITHackathon-main/train/set_$f.json
TIRED=$v $X $p --mode periodic --time $S --threads $T --seed $s --sym --coarse 0,90,180,270 --compact --fast --race --ends --out $o.json > $o.txt 2> $o.err
echo "$f $v s$s $(grep -o '"n":[0-9]*' $o.txt) best $(grep -oE 'k[0-9]+ [0-9.]+%' $o.txt | awk '{print $2}' | tr -d % | sort -n | tail -1) $(grep -oE 'starts [0-9]+' $o.txt | tail -1) $(tools/venv/Scripts/python bench/validate.py $p $o.json | grep -o '"valid": [a-z]*')" >> $OUT; }
export -f one; for s in $SD; do for f in "$@"; do for v in $V; do echo "$f $v $s"; done; done; done | xargs -P $P -L1 bash -c 'one $0 $1 $2'
