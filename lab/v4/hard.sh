#!/bin/bash
# hard.sh BASE.. : the 11 desktop files that are close to one more set or unsteady, time rule, at most 10 min per file, limit 1 %; one pass per BASE
cd /d/NCKH/HACKATHON-IU-2026; export PYTHONUTF8=1 FILES="000113 000438 000810 000924 000532 000522 000618 000668 000124 000577 000672"
for b in "$@"; do tools/venv/Scripts/python -u work/v4/adaptive.py work/v4/hard_$b $b 10 1 < /dev/null 2>&1 | tee work/v4/hard_$b.log; tools/venv/Scripts/python work/v4/an_hard.py; done
