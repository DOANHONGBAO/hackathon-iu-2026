# et.py BASE TAG... : paired table; over = mm too long before the squeeze, sq = after it (0 when it fits)
import re,sys,glob,os
import statistics as st
def rd(p):
    t=open(p,errors='ignore').read(); o=[float(x) for x in re.findall(r'-> over ([-\d.]+)',t)]; q=[float(x) for x in re.findall(r'SQUEEZE over [-\d.]+ -> ([-\d.]+)',t)]
    if '"ok"' not in t: return None
    ok='"ok":true' in t; ov=min(o) if o else 999
    return ov, (0 if ok else max(0,min(q)) if q else ov-20)
B=sys.argv[1]; D='D:/NCKH/HACKATHON-IU-2026/agents/weak3/et/'
for T in sys.argv[2:]:
    d=[];e=[];rows=[];w=[0,0]
    for p in sorted(glob.glob(D+B+'-0*.txt')):
        k=os.path.basename(p)[len(B)+1:]; q=D+T+'-'+k
        if not os.path.exists(q): continue
        a,b=rd(p),rd(q)
        if a and b: d.append(b[0]-a[0]); e.append(b[1]-a[1]); w[0]+=a[1]==0; w[1]+=b[1]==0; rows.append('%s %.0f>%.0f (%.1f>%.1f)'%(k[3:-4],a[0],b[0],a[1],b[1]))
    if len(d)>1: print(f'{T} vs {B}: n={len(d)} over {st.mean(d):+.1f} +- {st.stdev(d)/len(d)**.5:.1f}; squeezed {st.mean(e):+.1f} +- {st.stdev(e)/len(e)**.5:.1f}; fits {w[0]} -> {w[1]}'); print('   ',' | '.join(rows))
