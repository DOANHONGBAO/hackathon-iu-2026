# tune.sh SEC THREADS JOBS OUT "name:ENV=.. ENV=.." ... -- ids : block density only (no whole-sheet attempts)
S=$1; TH=$2; J=$3; OUT=$4; shift 4; V=(); while [ "$1" != -- ]; do V+=("$1"); shift; done; shift; export S TH OUT NOGLOB=1
one(){ f=$1; v=${2%%:*}; e=${2#*:}; r=$(env $e ./work/v4/v4s2.exe data/extracted/ITHackathon-main/train/$f.json --mode periodic --time ${T:-$S} --threads $TH --seed ${SEED:-1} --sym --coarse 0,90,180,270 --compact --fast --race --ends --out work/v4/tn_$f$v.json 2>/dev/null); rm -f work/v4/tn_$f$v.json
echo "$f $v $(echo "$r" | grep -oE 'k[0-9]+ [0-9.]+%' | awk '{print $2}' | sort -n | tail -1 | tr -d %) $(echo "$r" | grep -o 'starts [^)]*' | tail -1)" >> $OUT; }
export -f one; rm -f $OUT; for f in "$@"; do for v in "${V[@]}"; do echo "$f|$v"; done; done | xargs -P $J -I{} bash -c 'IFS="|" read -r f v <<< "{}"; one "$f" "$v"'
awk '{s[$2]+=$3; n[$2]++} END {for (v in s) print v, n[v], s[v]/n[v]}' $OUT | sort
