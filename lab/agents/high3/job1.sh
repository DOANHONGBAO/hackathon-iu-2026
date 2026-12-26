#!/bin/bash
cd /d/NCKH/HACKATHON-IU-2026/agents/high3
for s in 1 2; do
bash ab.sh base base.exe 3 20 $s
bash ab.sh new new1.exe 3 20 $s
HSMP=10,15,2 bash ab.sh s2 new1.exe 3 20 $s
HSMP=5,10,1 bash ab.sh s1 new1.exe 3 20 $s
FIRST=1 bash ab.sh first new1.exe 3 20 $s
FIRST=1 HSMP=10,15,2 bash ab.sh fs2 new1.exe 3 20 $s
done
