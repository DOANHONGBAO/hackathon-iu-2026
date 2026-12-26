cd /d/NCKH/HACKATHON-IU-2026/agents/ends
for mg in 0.6 1.0 0.4; do for i in 000335 000983 000568 000522 000644 000924 000888; do ./run/e17.exe ../../data/extracted/ITHackathon-main/train/set_$i.json --mode ends --blocks run/b_${i}_5.json --threads 2 --time 45 --seed 1 --margins $mg --method both --out run/x_n.json 2>/dev/null >> run/new.jsonl; done; done
