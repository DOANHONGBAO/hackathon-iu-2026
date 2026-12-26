import re,glob,json,collections as C
HI='000522 000568 000913 000801 000335 000870 000880 000124 000668 000672 000618 000850 000670 000438 000577'.split()
rows=[]
for f in glob.glob('kaggle/real/results/spade-ideas-r1[2-8]-*/*.jsonl'):
    for l in open(f,encoding='utf8'):
        j=json.loads(l); rows.append((f.split('ideas-')[1].split('-')[0],j['version'],j['file'][4:10],j['seed'],4,j))
for f in glob.glob('work/v4/t8/*.txt')+glob.glob('work/v4/t8b/*.txt')+glob.glob('work/v4/t8c/*.txt'):
    for l in open(f,encoding='utf8'):
        if l[0]=='{':
            j=json.loads(l); rows.append((f.split('/')[-1].split('\\')[0],'desk',j['file'][4:10],j['seed'],8,j))
def ev(log):
    out=[];
    for p in log.split('; '):
        m=re.match(r'([\d.]+)s (.*)',p)
        if m: out.append((float(m[1]),m[2]))
    return out
if __name__=='__main__':
    stat=C.defaultdict(list)
    tot=C.Counter(); n=0; same=C.Counter(); lead=[]
    fr=C.defaultdict(list)
    for r in rows:
        e=ev(r[5]['log']);
        if len(e)<4 or r[5]['sec']<200: continue
        n+=1
        # time in end stages which are not the last one / won / failed
        t0=None; prev=0; et=[]; 
        for i,(t,s) in enumerate(e):
            if s.startswith('ends n='): t0=t; nn=int(s.split('n=')[1].split()[0]); sp=float(s.split('spare ')[1][:-1])
            elif t0 is not None and ('too long' in s and not s.startswith('-')) : 
                won = i+1<len(e) and '(ends)' in e[i+1][1]
                et.append((t0,t-t0,sp,won,nn)); t0=None
        fin=r[5]['n']
        for (a,d,sp,won,nn) in et:
            last = a>220
            tot[('last' if last else 'early', 'won' if won else 'fail', 'final>=nn' if fin>=nn else 'final<nn')]+=d
            stat[('last' if last else 'early', 'won' if won else 'fail', 'final>=nn' if fin>=nn else 'final<nn')].append(d)
        rd=[(t,[ (x[0],float(x[1])) for x in re.findall(r'(k\d+) ([\d.]+)%',s)]) for t,s in e if s.startswith('round') or s.startswith('stage1')]
        for t,b in rd: fr[(r[4],int(t//25)*25)].append(b[0][1]-rd[-1][1][0][1])
        # final leader's position at each earlier round (approx: k of best)
    print(n,'runs')
    for k,v in sorted(stat.items()): print(k,'count',len(v),'mean secs %.0f'%(sum(v)/len(v)),'secs per run %.1f'%(sum(v)/n))
    for k,v in sorted(fr.items()): print(k,len(v),'%.2f'%(sum(v)/len(v)))
