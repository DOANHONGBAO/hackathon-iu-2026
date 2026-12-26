#!/bin/bash
# t.sh EXE METHOD SEC SEED MARGINS ids...   (dev mode: end stage only, on saved blocks)
cd /d/NCKH/HACKATHON-IU-2026/agents/ends; X=$1; M=$2; S=$3; SD=$4; MG=$5; shift 5
for i in $@; do ./run/$X ../../data/extracted/ITHackathon-main/train/set_$i.json --mode ends --blocks run/b_${i}_${BS:-5}.json --threads 2 --time $S --seed $SD --margins $MG --method $M --out run/x_$M.json 2>>run/t.err | tee -a run/ends.jsonl; done
