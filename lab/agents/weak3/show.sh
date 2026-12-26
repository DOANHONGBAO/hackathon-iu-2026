cd /d/NCKH/HACKATHON-IU-2026
for f in agents/weak3/et/[RF]?-*.txt; do echo "$(basename $f) $(grep -o '"ok":[a-z]*' $f) $(grep -oE '"sec":[0-9.]*' $f) | $(grep -oE 'over [-0-9.]+$' $f | awk '{a[NR]=$2} END{for(i=1;i<=8;i++) printf "%s ",a[int(NR*i/8)]}') | $(grep SQUEEZE $f | awk '{printf "%s:%s>%s ",$1,$4,$6}')"; done; date
