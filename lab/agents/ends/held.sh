cd /d/NCKH/HACKATHON-IU-2026/agents/ends; D=../../data/extracted/ITHackathon-main/train
for i in 000129 000982 000532 000670 000113 000913; do
  SAVEB=run/b_${i}_5.json ./run/e17.exe $D/set_$i.json --mode periodic --time 45 --threads 2 --seed 5 --out run/o.json --sym --coarse 0,90,180,270 --compact >> run/mk.jsonl 2>>run/mk.err
  for m in old both; do ./run/e17.exe $D/set_$i.json --mode ends --blocks run/b_${i}_5.json --threads 2 --time 45 --seed 1 --margins 0.8 --method $m --out run/x_h.json 2>run/h_${i}_$m.txt >> run/held.jsonl; done
done
