cd /d/NCKH/HACKATHON-IU-2026; export PYTHONUTF8=1; P="tools/venv/Scripts/python kaggle/real/push_ideas.py"
sleep 1500
for i in $(seq 1 30); do
  S=$(for a in 1 2 3; do ACC=$a $P status 30 2>&1 | grep -o 'Status\.[A-Z]*'; done); echo "$(date +%H:%M) $(echo $S)"
  [ "$(echo "$S" | grep -c 'COMPLETE\|ERROR\|CANCEL')" = 6 ] && break
  for a in 1 2 3; do ACC=$a $P logs 30 2>&1 | grep " min"; done
  sleep 240
done
for a in 1 2 3; do ACC=$a $P pull 30 > /dev/null 2>&1; done
python work/v4/an30.py; date +%T
