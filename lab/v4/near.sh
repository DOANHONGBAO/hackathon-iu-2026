#!/bin/bash
# near.sh BASE.. : seven more files whose best block came within .5 % of one more set, same rule as hard.sh (at most 10 min, limit 1 %)
cd /d/NCKH/HACKATHON-IU-2026; export PYTHONUTF8=1 FILES="000782 000568 000036 000801 000913 000644 000129"
for b in "$@"; do tools/venv/Scripts/python -u work/v4/adaptive.py work/v4/near_$b $b 10 1 < /dev/null 2>&1 | tee work/v4/near_$b.log; done
