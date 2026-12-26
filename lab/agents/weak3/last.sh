cd /d/NCKH/HACKATHON-IU-2026
until grep -q '"ok"' agents/weak3/et/FN-000924-3.txt 2>/dev/null; do sleep 0.5; done
kill 45480 53055 2>/dev/null
for p in $(ps -ef | grep "weak3/et.sh FB 90 4" | grep -v grep | awk '{print $2}'); do kill $p; done
for x in $(ps -W | grep 'weak3.e' | awk '{print $1}'); do kill $x 2>/dev/null; done; sleep 1; rm -f agents/weak3/et/FB-000810-4.*
OUTT=292 TH=3 EXE=f.exe bash agents/weak3/full292.sh 292 2 000810 000532; date
