#!/bin/bash
# pipe.sh EXE SEC SEED ids...: full solver with and without --ends, alternating; every layout checked
cd /d/NCKH/HACKATHON-IU-2026; X=agents/ends/run/$1; S=$2; SD=$3; shift 3
for i in $@; do for v in base ends; do
  F=""; [ $v = ends ] && F="--ends"
  case $i in btc*) P=data/btcmix100/$i.json;; *) P=data/extracted/ITHackathon-main/train/set_$i.json;; esac
  L=$($X $P --mode periodic --time $S --threads 2 --seed $SD --out agents/ends/run/p_$v.json --sym --coarse 0,90,180,270 --compact $F 2>>agents/ends/run/pipe.err | tail -1)
  C=$(PYTHONUTF8=1 tools/venv/Scripts/python bench/validate.py $P agents/ends/run/p_$v.json | tr -d '\n' | cut -c1-120)
  echo "{\"v\":\"$v\",\"r\":$L,\"check\":\"$(echo $C | tr -d '"')\"}" >> agents/ends/run/pipe.jsonl
done; done
