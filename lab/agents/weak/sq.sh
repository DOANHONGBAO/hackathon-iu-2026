# sq.sh EXE THREADS SEC VARIANTS dumps... : squeeze variants on recorded layouts, one thread each
cd /d/NCKH/HACKATHON-IU-2026; X=$1 T=$2 S=$3; export SQV=$4; shift 4
for d in "$@"; do CMPLOG=${LOG:-1} ./agents/weak/$X data/extracted/ITHackathon-main/train/set_000${d%-*}.json --mode sq --layout agents/weak/sq/$d.json --time $S --threads $T --seed ${SEED:-1} 2>&1 | grep "^SQ\|parts"; done
