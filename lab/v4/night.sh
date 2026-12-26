#!/bin/bash
# after the photo and large-garment tests: 2 minutes per file (40 files), then the rest of the double-time run
cd /d/NCKH/HACKATHON-IU-2026; until grep -q "^end" work/v4/photo/chain6.txt; do sleep 2; done
bash work/v4/t8s.sh 1; bash work/v4/t8x2.sh 1
