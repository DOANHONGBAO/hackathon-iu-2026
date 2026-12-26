cd /d/NCKH/HACKATHON-IU-2026; export EXE=f.exe TH=3; N="VAC=0.3 VACLP=1 EDGE=1 SIMPL=0.0002 RECOMP=5"
until grep -q '"ok"' agents/weak3/et/FN-000924-3.txt 2>/dev/null; do sleep 0.5; done
for p in $(ps -ef | grep "fit.sh" | grep -v grep | awk '{print $2}'); do kill $p; done
for p in $(ps -ef | grep "weak3/et.sh" | grep -v grep | awk '{print $2}'); do kill $p; done
for x in $(ps -W | grep "weak3" | awk '{print $1}'); do kill $x 2>/dev/null; done; sleep 1; rm -f agents/weak3/et/FB-000810-4.*
export MG=0.15; for f in 000810 000532 000588 000870 000410 000438 000332 000924; do bash agents/weak3/et.sh FM 90 3 "$N RST=0.3 DRYR=3 RSEC=2 SQALL=6" $f; done
