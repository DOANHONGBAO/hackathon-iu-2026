cd /d/NCKH/HACKATHON-IU-2026
until ! ps -ef | grep -q "[q]8.sh"; do sleep 2; done
bash agents/weak/full.sh w12.exe w12 000236 000810 000532 000870 000335 000438 > agents/weak/full_w12.txt
