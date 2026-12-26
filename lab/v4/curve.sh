cd /d/NCKH/HACKATHON-IU-2026
for f in 000129 000236 000870 000577 000588 000438 000113 000532; do for s in 7 8; do echo "set_$f $s"; done; done | xargs -P 4 -L1 bash -c 'CMPLOG=1 HOPT=12 ./work/v4/v4t.exe data/extracted/ITHackathon-main/train/$0.json --mode block --k 2 --sym --coarse 0,90,180,270 --fast --time 3 --threads 2 --seed $1 --out work/v4/c$0$1.json 2>&1 | grep -E "HOP|panic|error|CMPSYM" | sed "s/^/$0 /" > work/v4/hopt8_$0_$1.txt'
echo "3 s | 6 s | 12 s | 24 s | 48 s"; python work/v4/hd.py 'work/v4/hopt8_*.txt'; date +%H:%M
