cd /d/NCKH/HACKATHON-IU-2026; export EXE=e.exe TH=3; N="VAC=0.3 VACLP=1 EDGE=1 SIMPL=0.0002 RECOMP=5"
until grep -q '"ok"' agents/weak3/et/RN-000113-1.txt 2>/dev/null; do sleep 0.5; done
for p in $(ps -ef | grep "real.sh" | grep -v grep | awk '{print $2}'); do kill $p; done
for p in $(ps -ef | grep "weak3/et.sh" | grep -v grep | awk '{print $2}'); do kill $p; done
for x in $(ps -W | grep "weak3" | awk '{print $1}'); do kill $x 2>/dev/null; done; sleep 1; rm -f agents/weak3/et/RH-000113-1.*
export MG=-0.06; bash agents/weak3/et.sh RB 170 1 "VAC=0" 000924; bash agents/weak3/et.sh RN 170 1 "$N" 000924
export MG=0.15
for s in 3 4; do for f in 000810 000532 000588 000870 000410 000332 000438 000924; do bash agents/weak3/et.sh FB 90 $s "VAC=0" $f; bash agents/weak3/et.sh FN 90 $s "$N" $f; done; done
