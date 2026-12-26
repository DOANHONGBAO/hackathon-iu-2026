# ec.sh EXE SECONDS TAG METHOD ids... : end cost over time on saved blocks, 4 threads, one file after the other (margin .1: cannot fit)
cd /d/NCKH/HACKATHON-IU-2026; X=$1 S=$2 TG=$3 M=$4; shift 4
for f in "$@"; do CMPLOG=1 ./agents/weak/$X data/extracted/ITHackathon-main/train/set_$f.json --mode ends --blocks work/v4/blk2/set_$f.json --method $M --margins ${MG:-0.1} --time $S --threads 4 --seed ${SEED:-1} --out agents/weak/eo_$TG.json > agents/weak/ec_${TG}_$f.txt 2>&1; done
