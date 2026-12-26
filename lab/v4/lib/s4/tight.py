import sys,re,json,numpy as np,ends,tmpl
from concurrent.futures import ThreadPoolExecutor
# sheets whose last set was only just won: spare = 6000 - sets * period
J=[]
for d in ('t8','t8b','t8c','t8d','t8old_2','t8all_1','t8all_2'):
    try: ls=open(f'../../{d}.txt').read().splitlines()
    except OSError: continue
    for l in ls:
        m=re.search(r'"n":(\d+)',l); b=re.search(r'best ([\d.]+)',l)
        if not m or not b: continue
        G=tmpl.load(f'../../../../data/extracted/ITHackathon-main/train/set_{l[:6]}.json'); J.append((6000-int(m[1])*G['area']/float(b[1])/15,l[:6],d,int(m[1])))
J.sort(); J=[j for j in J if j[0]>-40]; seen=set(); K=[]
for j in J:
    if j[1] not in seen: seen.add(j[1]); K.append(j)
lo,hi=int(sys.argv[2]),int(sys.argv[3])
for sp,f,d,n in K[lo:hi]:
    o=[ends.one(f,f'../../{d}/{f}.json',float(sys.argv[1]),2.,side=s) for s in (0,1)]
    print(f,d,'sets',n,'spare %.0f mm |'%sp,' | '.join('n %d now %.1f near %.1f fresh %.1f small/room %.0f/%.0f'%(r['n'],r['now'],min(r['near']),min(r['fresh']),r['small'],r['room']) for r in o),flush=True)
