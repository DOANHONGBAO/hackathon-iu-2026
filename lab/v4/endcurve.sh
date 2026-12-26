# endcurve.sh EXE SECONDS TAG blocks... : end cost over time (margin 0 can never fit, so the search uses all its time)
cd /d/NCKH/HACKATHON-IU-2026; export X=$1 S=$2 TG=$3; shift 3
printf '%s\n' "$@" | xargs -P 2 -I{} bash -c 'f={}; g=${f%_*}; [ -f work/v4/blk2/$f.json ] && g=$f; CMPLOG=1 ./work/v4/$X data/extracted/ITHackathon-main/train/$g.json --mode ends --blocks work/v4/blk2/$f.json --method caps --margins ${MG:-0} --time $S --threads 4 --seed 1 --out work/v4/endout_$f.json > work/v4/ec_${TG}_$f.txt 2>&1'
python - "$TG" "$S" "$@" <<'P'
import sys,re
tg,S=sys.argv[1],float(sys.argv[2]); T=[t for t in (5,10,20,40,60,90,120,180,240) if t<=S]; tot=[0]*len(T); n=0
for f in sys.argv[3:]:
    best={}; cur=1e9; ov=[]
    for l in open(f'work/v4/ec_{tg}_{f}.txt',errors='ignore'):
        m=re.match(r'\s+([\d.]+)s .*-> over ([-\d.]+)',l)
        if m: ov.append((float(m[1]),float(m[2])))
    r=[min([o for t,o in ov if t<=x] or [float('nan')]) for x in T]; n+=1
    tot=[a+b for a,b in zip(tot,r)]; print(f,r)
print('mm at',T); print('mean',[round(a/n,1) for a in tot])
P
