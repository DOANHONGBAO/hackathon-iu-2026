#!/bin/bash
# waits for the double-time run, then measures 2 minutes per file
cd /d/NCKH/HACKATHON-IU-2026; until [ "$(grep -c util work/v4/t8x2_1.txt)" -ge 40 ]; do sleep 60; done; bash work/v4/t8s.sh 1
