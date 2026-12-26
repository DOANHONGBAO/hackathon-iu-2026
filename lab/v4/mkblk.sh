cd /d/NCKH/HACKATHON-IU-2026
printf '%s\n' 000257 000526 000586 000588 000924 000113 000438 000577 | xargs -P 2 -I{} bash -c 'SAVEBLK=work/v4/blk2/set_{}.json ./work/v4/v4r.exe data/extracted/ITHackathon-main/train/set_{}.json --mode periodic --time 120 --threads 4 --seed 3 --sym --coarse 0,90,180,270 --compact --fast --race --out work/v4/blkout_{}.json 2>/dev/null | grep -oE "k[0-9]+ [0-9.]+%" | sort -k2 -n | tail -1 | sed "s/^/{} /"'
date +%H:%M
