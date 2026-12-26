# A/B of the hop loop: files, 4 blocks each, same number of tries; prints seconds and mean density gained
cd /d/NCKH/HACKATHON-IU-2026/work; export BIG=0.12,0.78,1 PAT=10 SZLO=0.02 SZHI=0.1 BIGMV=0.7 EDGE=1 SIMPL=0.0002 VAC=0.3 VACLP=1
EXE=$1; N=${2:-40}; S=${3:-1}
for f in 000568 000870 000880 000950; do $EXE ../data/extracted/ITHackathon-main/train/set_$f.json --mode bench --blocks v4/full_81/${f}_1.blk --sym --coarse 0,90,180,270 --compact --fast --nb 4 --threads 4 --tries $N --seed $S --time 1000 2>&1 | tail -6 | cut -c1-400; done
