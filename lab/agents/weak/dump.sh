cd /d/NCKH/HACKATHON-IU-2026
one(){ f=$1; s=$2; m=$3; SQDUMP=agents/weak/sq/$f-$s.json CMPLOG=1 ./agents/weak/w13.exe data/extracted/ITHackathon-main/train/set_000$f.json --mode ends --blocks agents/weak/full/set_000$f-w12.blk --method pool --margins $m --time 50 --threads 3 --seed $s --out agents/weak/sq/o-$f-$s.json > agents/weak/sq/$f-$s.log 2>&1; }
export -f one
printf '%s\n' "335 1 0.2501" "532 1 0.4572" "810 1 0.3677" "438 1 0.2144" "870 1 0.2574" "335 2 0.2501" "532 2 0.4572" "810 2 0.3677" "438 2 0.2144" "870 2 0.2574" | xargs -P 2 -L 1 bash -c 'one $0 $1 $2'
grep -h "SQUEEZE" agents/weak/sq/*.log | wc -l
