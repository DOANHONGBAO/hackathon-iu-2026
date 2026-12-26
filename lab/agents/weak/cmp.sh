# cmp.sh SEC THREADS SEEDS EXES... : the end stage alone, near misses, old and new next to each other
cd /d/NCKH/HACKATHON-IU-2026; T=$1 H=$2 S=$3; shift 3; mkdir -p agents/weak/cmp; export T H
one(){ f=$1; m=$2; s=$3; x=$4; CMPLOG=1 ./agents/weak/$x.exe data/extracted/ITHackathon-main/train/set_000$f.json --mode ends --blocks agents/weak/full/set_000$f-w12.blk --method pool --margins $m --time $T --threads $H --seed $s --out agents/weak/cmp/$f-$s-$x.json > agents/weak/cmp/$f-$s-$x.log 2>&1; }
export -f one
for s in $S; do for f in "335 0.2501" "532 0.4572" "810 0.3677" "438 0.2144" "870 0.2574"; do for x in "$@"; do echo "$f $s $x"; done; done; done | xargs -P 2 -L 1 bash -c 'one $0 $1 $2 $3'
