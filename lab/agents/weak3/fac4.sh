cd /d/NCKH/HACKATHON-IU-2026
until grep -q '"ok"' agents/weak3/et/V-000438-1.txt 2>/dev/null; do sleep 0.5; done
for p in $(ps -ef | grep fac3.sh | grep -v grep | awk '{print $2}'); do kill $p; done
for p in $(ps -ef | grep "weak3/et.sh" | grep -v grep | awk '{print $2}'); do kill $p; done
for x in $(ps -W | grep "weak3" | awk '{print $1}'); do kill $x 2>/dev/null; done
sleep 1; rm -f agents/weak3/et/*-000924-2.*
export EXE=c.exe
for f in 000924 000113 000810 000588 000532 000870 000410; do bash agents/weak3/et.sh B 60 2 "VAC=0" $f; bash agents/weak3/et.sh W 60 2 "VAC=0.3 VACLP=1" $f; done
