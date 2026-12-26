import glob,re,os
for f in sorted(glob.glob('agents/weak/cmp/*.log')):
    t=open(f,errors='replace').read(); q=re.findall(r'([\d.]+)s SQUEEZE over ([\d.-]+) -> ([\d.-]+) in ([\d.]+)s *(\w*)',t)
    o=re.findall(r'over ([\d.]+)',t)
    if 'COST' not in t: print(os.path.basename(f),'running');continue
    print(os.path.basename(f)[:-4],'HIT at %s s'%[x[0] for x in q if x[4]=='valid'][0] if any(x[4]=='valid' for x in q) else 'miss', 'best after squeeze',min([float(x[2]) for x in q],default=None),'squeezes',len(q),'last over',o[-1],'NOTVALID' if 'NOT VALID' in t else '')
