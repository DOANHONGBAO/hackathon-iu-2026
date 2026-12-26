cd /d/NCKH/HACKATHON-IU-2026; export PYTHONUTF8=1; P="tools/venv/Scripts/python kaggle/real/push_ideas.py"
W() { sleep $2; for i in $(seq 1 40); do S=$(for a in 1 2 3; do ACC=$a $P status $1 2>&1 | grep -o 'Status\.[A-Z]*'; done); echo "$(date +%H:%M) r$1 $(echo $S)"; [ "$(echo "$S" | grep -c 'COMPLETE\|ERROR\|CANCEL')" = 6 ] && break; sleep 120; done; for a in 1 2 3; do ACC=$a $P pull $1 > /dev/null 2>&1; done; python work/v4/an$1.py; }
W 30 1200
for a in 1 2 3; do ACC=$a DSR=29 SRC=bench_ideas31.py SEEDS="[3, 4, 5, 6]" $P run 31 2>&1 | grep -ciE "successfully"; done
W 31 1500; date +%T
