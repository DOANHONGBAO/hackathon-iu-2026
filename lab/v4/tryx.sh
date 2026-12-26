# try.sh SEC THREADS PAR variants-file ids...   (runs PAR jobs at once, prints sets/density/validity)
cd /d/NCKH/HACKATHON-IU-2026; S=$1; TH=$2; J=$3; V=$4; shift 4; mkdir -p work/v4/tryn; export PYTHONUTF8=1
one(){ f=$1; v=$2; a=$3; case $f in set*) p=data/extracted/ITHackathon-main/train/$f.json;; btc*) p=data/btcmix100/$f.json;; *) p=data/mix100/$f.json;; esac; o=work/v4/tryn/$f-$v; ./work/v4/v4x.exe $p --mode periodic --time $S --threads $TH --seed 1 --out $o.json $a > $o.txt 2> $o.err
echo "$f $v $(grep -o '"n":[0-9]*' $o.txt) best $(grep -oE 'k[0-9]+ [0-9.]+%' $o.txt | awk '{print $2}' | sort -n | tail -1) $(tools/venv/Scripts/python bench/validate.py $p $o.json | grep -o '"valid": [a-z]*') $(grep -v '^HOP\|^COMPACT' $o.err | head -c 200)"; }
export -f one; export S TH; for f in "$@"; do while read -r v a; do echo "$f|$v|$a"; done < $V; done | xargs -P $J -I{} bash -c 'IFS="|" read -r f v a <<< "{}"; one "$f" "$v" "$a"' | sort
