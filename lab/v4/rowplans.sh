cd /d/NCKH/HACKATHON-IU-2026; export R=data/extracted/ITHackathon-main/train
ls $R | xargs -P 2 -I{} bash -c 'echo "{} $(./work/v4/v4p.exe $R/{} --mode rowplan --loss 0.003 --out work/v4/tryn/rp_{} )"' > work/v4/rowplan_rs.txt 2>/dev/null; rm -f work/v4/tryn/rp_*
