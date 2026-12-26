# full.sh EXE TAG ids... : 292 s runs, 4 threads, one at a time, blocks of every round saved
cd /d/NCKH/HACKATHON-IU-2026; X=$1 T=$2; shift 2; mkdir -p agents/weak/full; export PYTHONUTF8=1
for i in "$@"; do f=set_$i; p=data/extracted/ITHackathon-main/train/$f.json; o=agents/weak/full/$f-$T
CMPLOG=1 SAVEBLK=$o.blk ./agents/weak/$X $p --mode periodic --time 292 --threads 4 --seed ${SEED:-1} --sym --coarse 0,90,180,270 --compact --fast --race --ends --saveall --out $o.json > $o.txt 2> $o.err
echo "$f $T $(grep -o '"n":[0-9]*' $o.txt) best $(grep -oE 'k[0-9]+ [0-9.]+%' $o.txt | awk '{print $2}' | sort -n | tail -1) $(tools/venv/Scripts/python bench/validate.py $p $o.json | grep -o '"valid": [a-z]*') $(grep -oE '[0-9.]+s ends n=[0-9]+ spare [-0-9.]+%|[0-9.-]+ mm too long|n=[0-9]+ \([a-z ]+\)' $o.txt | tr '\n' ',')"; done
