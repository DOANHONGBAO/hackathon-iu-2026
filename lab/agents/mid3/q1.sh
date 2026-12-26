cd /d/NCKH/HACKATHON-IU-2026
until grep -q done agents/mid3/res/starts1.txt; do sleep 2; done
IDS="000036 000129 000644 000782 000797"; rm -f agents/mid3/res/probe0.txt agents/mid3/res/probe1.txt agents/mid3/res/crit.txt
for f in $IDS; do   # fresh blocks, 40 s each: outcome of the tries, end blocks kept
VARS="probe=1" SAVEV=agents/mid3/stall/$f ./agents/mid3/m.exe data/extracted/ITHackathon-main/train/set_$f.json --fast --mode vars --blocks agents/mid3/blk/${f}_s1.0 --nb 2 --hop 60 --threads 2 --seed 1 --out agents/mid3/res/tmp_q.json 2>&1 | grep -E "VAR|PRB|panic" | sed "s/^/$f /" >> agents/mid3/res/probe0.txt; done
for f in $IDS; do for b in agents/mid3/stall/${f}_*; do   # the same on the blocks after that
VARS="probe=1" ./agents/mid3/m.exe data/extracted/ITHackathon-main/train/set_$f.json --fast --mode vars --blocks $b --nb 1 --hop 20 --threads 1 --seed 2 --out agents/mid3/res/tmp_q.json 2>&1 | grep -E "VAR|PRB|panic" | sed "s/^/$f /" >> agents/mid3/res/probe1.txt &
./agents/mid3/m.exe data/extracted/ITHackathon-main/train/set_$f.json --fast --mode crit --blocks $b --nb 1 --threads 1 --out agents/mid3/res/tmp_r.json 2>&1 | grep -E "CRIT|panic" | sed "s/^/$f /" >> agents/mid3/res/crit.txt; wait; done; done
echo fin
