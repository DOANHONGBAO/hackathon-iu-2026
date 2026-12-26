cd /d/NCKH/HACKATHON-IU-2026; A="000113 000257 000438 000526 000577 000586 000588 000924"
until grep -q COST agents/weak/ec_p5_000924.txt 2>/dev/null; do sleep 2; done
export BONUS=45 DRY=20 KICKS=0.3,0.2,0.15
NVAR=3 bash agents/weak/ec.sh w4.exe 30 p6 pool $A
CAPW=0.9 bash agents/weak/ec.sh w4.exe 30 p7 pool $A
PYTHONUTF8=1 python agents/weak/curve.py base p1 p2 p4 p5 p6 p7 -- $A | grep mean
