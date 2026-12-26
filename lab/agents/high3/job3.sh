#!/bin/bash
cd /d/NCKH/HACKATHON-IU-2026/agents/high3; export CD2=1
for s in 1 2 3 4; do
bash fix.sh c new5.exe 40 $s
LPP=60 bash fix.sh cp new5.exe 40 $s
export LPP=60 CUT=1
bash fix.sh cc new5.exe 40 $s
HSMP=10,15,2 bash fix.sh cc102 new5.exe 40 $s
FIRST=1 HSMP=10,15,2 bash fix.sh ccf102 new5.exe 40 $s
HSMP=10,10,3 bash fix.sh cc103 new5.exe 40 $s
HSMP=20,20,2 bash fix.sh cc202 new5.exe 40 $s
unset LPP CUT
done
