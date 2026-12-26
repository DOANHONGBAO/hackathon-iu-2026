cd /d/NCKH/HACKATHON-IU-2026
until [ $(ls work/v4/hopt6_*.txt 2>/dev/null | wc -l) = 16 ] && ! tasklist | grep -qi "v4y.exe\|v4x.exe"; do sleep 4; done
cp work/v4/new_src/*.rs v4/src/
bash v4/build.sh | grep -E "^error|Finished" -A6; cp v4/target/release/rapxep.exe work/v4/v4z.exe
for f in 000129 000236 000870 000577 000588 000438 000113 000532; do for s in 7 8; do echo "set_$f $s"; done; done | xargs -P 4 -L1 bash -c 'CMPLOG=1 HOPT=12 ./work/v4/v4z.exe data/extracted/ITHackathon-main/train/$0.json --mode block --k 2 --sym --coarse 0,90,180,270 --fast --time 3 --threads 2 --seed $1 --out work/v4/c$0$1.json 2>&1 | grep -E "HOP|panic|error|CMPSYM" | sed "s/^/$0 /" > work/v4/hopt7_$0_$1.txt'
echo "now | half at empty spots | all at empty spots | exchange | fill | all three"; python work/v4/hopt.py 'work/v4/hopt7_*.txt'; date +%H:%M
