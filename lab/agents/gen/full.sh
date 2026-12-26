# full.sh EXE SEC JOBS "name:ENV=.. ENV=.." ... -- ids : complete runs, 2 threads each; result = density of the best block and number of sets
cd /d/NCKH/HACKATHON-IU-2026; export X=$1 S=$2; J=$3; shift 3; V=(); while [ "$1" != "--" ]; do V+=("$1"); shift; done; shift; mkdir -p agents/gen/full; export PYTHONUTF8=1
one(){ f=$1; v=$2; n=${v%%:*}; e=${v#*:}; p=data/extracted/ITHackathon-main/train/set_$f.json; o=agents/gen/full/$f-$n
env $e ./agents/gen/$X $p --mode periodic --time $S --threads 2 --seed ${SEED:-1} --sym --coarse 0,90,180,270 --compact --fast --race --ends --out $o.json > $o.txt 2> $o.err
echo "$f $n $(grep -o '"n":[0-9]*' $o.txt) best $(grep -oE 'k[0-9]+ [0-9.]+%' $o.txt | awk '{print $2}' | sort -n | tail -1) $(tools/venv/Scripts/python bench/validate.py $p $o.json | grep -o '"valid": [a-z]*') $(date +%H:%M)"; }
export -f one; for f in "$@"; do for v in "${V[@]}"; do echo "$f|$v"; done; done | xargs -P $J -I{} bash -c 'IFS="|" read -r f v <<< "{}"; one "$f" "$v"'
