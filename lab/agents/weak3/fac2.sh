cd /d/NCKH/HACKATHON-IU-2026; export EXE=b.exe
for s in 1 2; do for f in 000532 000810 000410 000332 000588 000870 000924 000113 000335 000438; do
bash agents/weak3/et.sh B 60 $s "VAC=0" $f; bash agents/weak3/et.sh V 60 $s "VAC=0.2" $f
bash agents/weak3/et.sh G 60 $s "VAC=0.2 EDGE=1 SIMPL=0.0002 RECOMP=5" $f; done; done
