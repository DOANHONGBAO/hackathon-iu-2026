# pool.sh EXE N ids : collects hop curves of many starts, 4 threads
cd /d/NCKH/HACKATHON-IU-2026; X=$1; N=$2; shift 2
for f in "$@"; do POOL=$N ./agents/gen/$X data/extracted/ITHackathon-main/train/set_$f.json --mode periodic --time 290 --threads 4 --seed 5 --sym --coarse 0,90,180,270 --compact --fast --race --ends --out agents/gen/tmp_pool.json 2>&1 | grep -E "POOL|panic" | sed "s/^/set_$f /" > agents/gen/pool_$f.txt; echo "$f $(wc -l < agents/gen/pool_$f.txt) $(date +%H:%M)"; done
