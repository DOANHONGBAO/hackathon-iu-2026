cd /d/NCKH/HACKATHON-IU-2026; A="000113 000257 000438 000526 000577 000586 000588 000924"
CAPW=0.7 WMAX=4 WSTEP=0.3 bash agents/weak/ec.sh w7.exe 30 p9 pool $A
PYTHONUTF8=1 python agents/weak/curve.py base p5 p7 p8 p9 -- $A | grep "mean\|p9"
