#!/bin/bash
# Runs the solver 292 s on every file in tests/ with all CPUs, keeps the laptop awake meanwhile. Start again to resume.
cd "$(dirname "$(readlink -f "$0")")" || exit 1
if [ -z "$SPADE_AWAKE" ] && command -v systemd-inhibit > /dev/null; then
  export SPADE_AWAKE=1
  for w in idle:sleep:handle-lid-switch idle:sleep idle; do
    systemd-inhibit --what=$w --why=spade true 2> /dev/null && exec systemd-inhibit --what=$w --who=SPaDe --why="Dang chay do" bash "$0"
  done
fi
grep -q avx2 /proc/cpuinfo || { echo "CPU nay khong co AVX2, bao lai cho minh nhe."; exit 1; }
chmod +x rapxep; TH=$(nproc); { lscpu; free -g; } > may.txt; SEC=${SEC:-292}
set -- tests/*.json; i=0; echo "Bat dau: $# file, $TH luong, khoang $(( $# * SEC / 60 )) phut. Dung dong cua so nay."
for f in "$@"; do
  i=$((i + 1)); n=$(basename "$f" .json); [ -s "out/$n.json" ] && continue
  echo "$(date +%H:%M) [$i/$#] $n"
  ./rapxep "$f" --mode periodic --time $SEC --threads $TH --seed 1 --sym --coarse 0,90,180,270 --compact --fast --race --ends --out "out/$n.tmp" > "out/$n.txt" 2> "out/$n.err" && mv "out/$n.tmp" "out/$n.json" || { echo "Loi o $n:"; tail -3 "out/$n.err"; }
done
tar czf ~/ket_qua_laptop.tar.gz out may.txt && echo "XONG. Gui file ket_qua_laptop.tar.gz (trong thu muc Home) vao khung chat."
