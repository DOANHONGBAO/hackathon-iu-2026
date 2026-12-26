#!/bin/bash
# cost.sh TAG EXE SEC SEEDS ids... : end cost in mm (length of n sets minus n times the length of one set in the pattern)
cd /d/NCKH/HACKATHON-IU-2026/agents/ends; T=$1; X=$2; S=$3; SDS=$4; shift 4
for sd in $SDS; do for i in $@; do
  CMPLOG=1 ./run/$X ../../data/extracted/ITHackathon-main/train/set_$i.json --mode ends --blocks run/b_${i}_5.json --threads 2 --time $S --seed $sd --margins 0.02 --method caps --out run/x_c.json >/dev/null 2>run/c_${T}_${i}_$sd.txt
  echo "$T $S $sd $i $(grep COST run/c_${T}_${i}_$sd.txt)" >> run/cost.txt
done; done
