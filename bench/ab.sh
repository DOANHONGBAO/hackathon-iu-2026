#!/bin/bash
cd "$(dirname "$0")/.."
set -eu
mkdir -p runs
exe=./solver/target/release/rapxep
if [ -f "$exe.exe" ]; then exe="$exe.exe"; fi
for v in "0 0" "4 0" "0 1.0" "0 0.5"; do set -- $v; for f in 000010 000030 000040 000050 000060 000070; do
 R=$(GAP=-9 FRESH=$1 LNSP=$2 $exe data/extracted/ITHackathon-main/train/set_$f.json --time 80 --out runs/ab.json)
 echo "fresh=$1 lns=$2 $f $(echo $R | grep -oE 'k[0-9] [0-9.]+%' | sort -k2 -t' ' -n | tail -1)" >> runs/ab.txt; done; done
