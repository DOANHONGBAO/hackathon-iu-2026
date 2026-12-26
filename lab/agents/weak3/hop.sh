cd /d/NCKH/HACKATHON-IU-2026; rm -f agents/weak3/hop_*.txt; export SECONDS
for f in 000532 000810 000588 000924 000113 000335 000438 000236 000870; do for a in O E S; do case $a in O) EV="EDGE=0";; E) EV="EDGE=1";; S) EV="EDGE=1 SIMPL=0.0002";; esac
env $EV RECOMP=3 ./agents/weak3/d.exe data/extracted/ITHackathon-main/train/set_$f.json --mode ends --blocks agents/weak3/blk/$f.json --method hop --time 8 --threads 2 --fast --seed 1 --out /tmp/x.json 2>/dev/null | grep HOP >> agents/weak3/hop_$a.txt; done; done
