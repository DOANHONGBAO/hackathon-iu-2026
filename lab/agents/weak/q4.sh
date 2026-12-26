# carry test: first half of the time on the blocks of round 3, second half on those of the last round; with and without carrying ends over
cd /d/NCKH/HACKATHON-IU-2026; R=data/extracted/ITHackathon-main/train
for f in 000257 000588 000526; do b=agents/weak/full/set_$f-w7.blk; [ -s $b.3 ] || continue
for c in 0 6; do BLK1=$b.3 NCARRY=$c CMPLOG=1 ./agents/weak/w7.exe $R/set_$f.json --mode ends --blocks $b --method pool2 --margins 0.05 --time 50 --threads 4 --seed 1 --out agents/weak/eo_c.json > agents/weak/cy_${c}_$f.txt 2>&1
echo "$f carry $c: $(awk '/SECOND/{s=1} s' agents/weak/cy_${c}_$f.txt | grep -E '^ +[0-9.]+s .*over' | awk '{t=$1+0; o=$NF; if(m==""||o<m)m=o; for(i=1;i<=4;i++){split("3 8 15 25",T," "); if(t<=T[i]) r[i]=m}} END{print "after 3/8/15/25 s:",r[1],r[2],r[3],r[4]}') $(grep -c 'CARRY.*->.*->' agents/weak/cy_${c}_$f.txt) of $(grep -c CARRY agents/weak/cy_${c}_$f.txt) carried"; done; done
