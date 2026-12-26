cd /d/NCKH/HACKATHON-IU-2026; B="pat=10,szlo=.02,szhi=.1,probe=1"
i=0; for v in "" ",big=1" ",ban=1,big=1" ",ban=1,big=1,banr=.15" ",cut=1,big=1" ",ban=1,big=1,cut=1"; do rm -f agents/mid3/res/pr_$i.txt
for f in 000036_0 000129_0 000782_0 000797_1; do echo $f; done | xargs -P 2 -I{} bash -c 'f={}; VARS="'$B$v'" ./agents/mid3/m3.exe data/extracted/ITHackathon-main/train/set_${f%_*}.json --fast --mode vars --blocks agents/mid3/stall/${f}_0_0.json --nb 1 --hop 15 --threads 1 --seed 5 --out agents/mid3/res/tmp_{}.json 2>&1 | grep -E "VAR|PRB|panic" | sed "s/^/{} /" > agents/mid3/res/pr_'$i'_{}.txt'
cat agents/mid3/res/pr_${i}_*.txt > agents/mid3/res/pr_$i.txt; echo "== $i $v"; python agents/mid3/prb2.py agents/mid3/res/pr_$i.txt; i=$((i+1)); done
