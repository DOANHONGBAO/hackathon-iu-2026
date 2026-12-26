import re,glob,os,statistics as st
D='D:/NCKH/HACKATHON-IU-2026/agents/weak3/et/'
def rd(p):
    if not os.path.exists(p): return None
    t=open(p,errors='ignore').read()
    if '"ok"' not in t: return None
    o=min([float(x) for x in re.findall(r'-> over ([-\d.]+)',t)]); q=[(float(a),float(b)) for a,b in re.findall(r'SQUEEZE over ([-\d.]+) -> ([-\d.]+)',t)]
    return ('FIT' if '"ok":true' in t else ''),o,(min(b for _,b in q) if q else None),len(q),float(re.search(r'"sec":([\d.]+)',t)[1])
for pre in ('F','R'):
    ks=sorted({re.search(r'-(\d{6}-\d)',f)[1] for f in glob.glob(D+pre+'?-0*.txt')})
    for k in ks: print(k,' | '.join('%s: '%a+('%s over %.1f squeezed %s (%d) %.0fs'%rd(D+pre+a+'-'+k+'.txt') if rd(D+pre+a+'-'+k+'.txt') else '-') for a in 'BNMH'))
