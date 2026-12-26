# starts.sh SEC ids... : 8 independent starts per configuration, each compacted; prints sorted block densities
cd /d/NCKH/HACKATHON-IU-2026; S=$1; shift
for f in "$@"; do case $f in set*) p=data/extracted/ITHackathon-main/train/$f.json; co="--coarse 0,90,180,270";; btc*) p=data/btcmix100/$f.json; co="";; esac
for c in "1:" "2:" "1:--sym" "2:--sym"; do echo "$f k${c%%:*} ${c#*:} $(./work/v4/v4s.exe $p --mode block --k ${c%%:*} ${c#*:} $co --compact --time $S --threads 8 --out work/v4/st.json | grep -o 'dens.*')"; done; done
