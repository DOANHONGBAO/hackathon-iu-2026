#!/bin/bash
# ab.sh EXE SEC MARGINS SEEDS ids...  old end stage against the new one ("both" = what periodic --ends does), alternating
cd /d/NCKH/HACKATHON-IU-2026/agents/ends; X=$1; S=$2; MG=$3; SDS=$4; shift 4
for mg in $MG; do for sd in $SDS; do for i in $@; do for m in old both; do
  L=$(./run/$X ../../data/extracted/ITHackathon-main/train/set_$i.json --mode ends --blocks run/b_${i}_5.json --threads 2 --time $S --seed $sd --margins $mg --method $m --out run/x_$m.json 2>>run/ab.err)
  echo "$L" >> run/ab.jsonl
done; done; done; done
