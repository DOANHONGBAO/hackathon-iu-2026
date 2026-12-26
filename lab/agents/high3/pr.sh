#!/bin/bash
# tri.sh TIME "files" "seeds" : base, new build with default switches and QUICK=1 at the same moment, one thread each
cd /d/NCKH/HACKATHON-IU-2026; mkdir -p agents/high3/pr
one() { IFS=. read f s a <<< "$2"; o=agents/high3/pr/${f}_${s}_$a; p=data/extracted/ITHackathon-main/train/set_$f.json; x=quick.exe; [ $a = base ] && x=base.exe; [ $a = quick ] && export QUICK=1
./agents/high3/$x $p --mode periodic --time $1 --threads 1 --seed $s --sym --coarse 0,90,180,270 --compact --fast --race --ends --out $o.json > $o.txt 2> $o.err
echo "$f $s $a $(grep -oE '"(n|util)":[0-9.]*' $o.txt | tr '\n' ' ') best $(grep -oE 'k[0-9]+ [0-9.]+%' $o.txt | awk '{print $2}' | sort -n | tail -1) $(PYTHONUTF8=1 tools/venv/Scripts/python bench/validate.py $p $o.json | grep -o '"valid": [a-z]*') $(grep -o 'starts [0-9]* levels [^h]*hops [0-9]*' $o.txt | tail -1)" >> agents/high3/pr.txt; }
export -f one; for s in $3; do for f in $2; do echo $f.$s.base; echo $f.$s.newdef; done; done | xargs -P 3 -I{} bash -c "one $1 {}"
