cd /d/NCKH/HACKATHON-IU-2026
for f in 000924 000113 000532 000810 000410 000332 000588 000870; do
bash agents/weak3/et.sh b 75 1 "VAC=0" $f; bash agents/weak3/et.sh v 75 1 "VAC=0.12" $f
bash agents/weak3/et.sh r 75 1 "RST=0.3 XFER=0.3" $f; bash agents/weak3/et.sh vr 75 1 "VAC=0.12 RST=0.3 XFER=0.3" $f; done
