#!/bin/bash
# save good blocks once: mk.sh SEC SEED ids...
cd /d/NCKH/HACKATHON-IU-2026; S=$1; SD=$2; shift 2
for i in $@; do SAVEB=agents/ends/run/b_${i}_$SD.json agents/ends/run/e6.exe data/extracted/ITHackathon-main/train/set_$i.json --mode periodic --time $S --threads 2 --seed $SD --out agents/ends/run/o_$i.json --sym --coarse 0,90,180,270 --compact >> agents/ends/run/mk.jsonl 2>>agents/ends/run/mk.err; done
