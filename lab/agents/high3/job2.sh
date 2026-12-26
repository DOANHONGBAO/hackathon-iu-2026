#!/bin/bash
cd /d/NCKH/HACKATHON-IU-2026/agents/high3; rm -f res/fx_*.txt
for s in 1 2 3; do
bash fix.sh base base.exe 40 $s
bash fix.sh new new3.exe 40 $s
CD2=1 bash fix.sh cd2 new3.exe 40 $s
FIRST=1 bash fix.sh first new3.exe 40 $s
HSMP=10,15,2 bash fix.sh s2 new3.exe 40 $s
HSMP=5,10,1 bash fix.sh s1 new3.exe 40 $s
CD2=1 FIRST=1 HSMP=10,15,2 bash fix.sh all2 new3.exe 40 $s
done
