cd /d/NCKH/HACKATHON-IU-2026
while tasklist | grep -qi "v4l.exe"; do sleep 3; done
cp work/v4/new_src/*.rs v4/src/ && bash v4/build.sh | grep -E "^error|Finished" -A6; cp v4/target/release/rapxep.exe work/v4/v4m.exe
for x in v4l v4m; do HOPT=2 CMPLOG=3 ./work/v4/$x.exe data/extracted/ITHackathon-main/train/set_000129.json --mode block --k 2 --sym --coarse 0,90,180,270 --fast --time 2 --threads 1 --seed 7 --out work/v4/cprof.json 2> work/v4/prof_$x.txt >/dev/null; done
python - <<'P'
import re
for x in ('v4l','v4m'):
    n=0;b=s=0;it=0;none=0;first=[]
    for l in open(f'work/v4/prof_{x}.txt'):
        m=re.search(r'part pairs (\d+) rows (\d+) tr ([\d.]+) \| build (\d+) solve ([\d.]+) ms, (.*)',l)
        if m:
            q=re.match(r'Some\(\((\d+), ([-\d.e]+)',m[6]); n+=1;b+=float(m[4]);s+=float(m[5]); none+=q is None; it+=int(q[1]) if q else 0
            if len(first)<4: first.append(m[6][:60])
    print(x,'steps',n,'build',round(b/n,2),'solve ms',round(s/n,2),'iterations',round(it/n,1),'failed',none,first)
P
