# hrun.sh EXE OUT "labels" : hop comparison, 2 processes x 2 threads (4 threads in all). env FILES, SEEDS, HT (seconds per variant)
cd /d/NCKH/HACKATHON-IU-2026; export EXE=$1 OUT=$2 HT=${HT:-12} K=${K:-2}
for f in ${FILES:-000129 000236 000870 000577 000588 000438 000113 000532}; do for s in ${SEEDS:-7 8}; do echo "set_$f $s"; done; done | xargs -P 2 -L1 bash -c 'CMPLOG=1 HOPT=$HT ./agents/gen/$EXE data/extracted/ITHackathon-main/train/$0.json --mode block --k $K --sym --coarse 0,90,180,270 --fast --time 3 --threads 2 --seed $1 --out agents/gen/tmp_$0$1.json 2>&1 | grep -E "HOP|panic|error|CMPSYM|TRY" | sed "s/^/$0 /" > agents/gen/${OUT}_$0_$1.txt'
echo "$3"; python agents/gen/hd.py "agents/gen/${2}_*.txt"; grep -c panic agents/gen/${2}_*.txt | grep -v ":0"; date +%H:%M
