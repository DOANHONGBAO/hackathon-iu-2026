cd /d/NCKH/HACKATHON-IU-2026; export EXE=b.exe
r() { s=$1; f=$2; bash agents/weak3/et.sh B 60 $s "VAC=0" $f; bash agents/weak3/et.sh V 60 $s "VAC=0.2" $f; }
for f in 000332 000588 000870 000335 000438; do [ $f = 000332 -a "$(grep -c \"ok\" agents/weak3/et/V-000332-1.txt)" = 1 ] || r 1 $f; done
for f in 000924 000113 000532 000810 000410 000332; do r 2 $f; done
