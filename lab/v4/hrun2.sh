# hrun.sh EXE OUTPREFIX LABEL : hop comparison on 32 blocks, 4 processes x 2 threads
cd /d/NCKH/HACKATHON-IU-2026; export EXE=$1 OUT=$2
for f in 000129 000236 000870 000577 000588 000438 000113 000532; do for s in ${SEEDS:-7 8}; do echo "set_$f $s"; done; done | xargs -P ${PAR:-4} -L1 bash -c 'CMPLOG=1 HOPT=12 ./work/v4/$EXE data/extracted/ITHackathon-main/train/$0.json --mode block --k 2 --sym --coarse 0,90,180,270 --fast --time 3 --threads 2 --seed $1 --out work/v4/c$0$1.json 2>&1 | grep -E "HOP|panic|error|CMPSYM" | sed "s/^/$0 /" > work/v4/${OUT}_$0_$1.txt'
echo "$3"; python work/v4/hd.py "work/v4/${2}_*.txt"; grep -c panic work/v4/${2}_*.txt | grep -v ":0"; date +%H:%M
