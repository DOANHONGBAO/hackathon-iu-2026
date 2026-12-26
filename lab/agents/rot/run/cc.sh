cd /d/NCKH/HACKATHON-IU-2026
for f in 002 079 093 003 099; do echo "== $f"; CMPLOG=1 CMPCMP=1 agents/rot/run/v1.exe data/btcmix100/btc_$f.json --mode block --k 2 --time 8 --threads 2 --seed 1 --sym 2>&1 | grep -E "COMP|dens"; done
