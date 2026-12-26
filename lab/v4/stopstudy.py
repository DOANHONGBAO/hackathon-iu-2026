# which runs are worth more time? spare = room (in % of the fabric) that the best block leaves for ONE MORE set, at time t and at the end
import re,glob,json,sys,collections,numpy as np; sys.path.insert(0,'lib'); import tmpl
A={}
def area(f):
    f=f.replace('set_','').replace('.json','')
    if f not in A: A[f]=tmpl.load(f'../../data/extracted/ITHackathon-main/train/set_{f}.json')['area']
    return A[f]
def parse(f,log,n,sec):
    P=[(float(t),max(float(x) for x in re.findall(r'k\d+ ([\d.]+)%',b))) for t,b in re.findall(r'([\d.]+)s (?:stage1|round\d+) ([^;(]*)',log) if '%' in b]
    N=[(float(t),int(m)) for t,m in re.findall(r'([\d.]+)s (?:shelves )?n=(\d+)',log)]
    return dict(f=f.replace('set_','').replace('.json',''),P=P,N=N,n=n,sec=sec)
S=lambda f,b,n:100*(6000*15*b/area(f)/n-1)
R=[]
for d,s in (('t8all_1',292),('t8all_2',292),('t8y_1',584),('t8x2_1',584)):
    for p in glob.glob(d+'/*.txt'):
        try: j=json.loads(open(p,encoding='utf-8',errors='replace').read().strip().splitlines()[-1])
        except Exception: continue
        R.append(dict(parse(j['file'],j['log'],j['n'],s),src=d))
for r in (38,39,40,41):
    for p in glob.glob(f'../../kaggle/real/results/spade-ideas-r{r}-*/*.jsonl'):
        for l in open(p):
            x=json.loads(l)
            if x['arm'] in ('no','x2','x4'): R.append(dict(parse(x['file'],x['log'],x['n'],{'x2':584,'x4':1168}.get(x['arm'],292)),src=f'k{x["seed"]}'))
at=lambda L,t,z:max([v for u,v in L if u<=t],default=z)
def tab(T,Q,title):
    print('\n'+title); bins=[-9,-3,-2,-1.5,-1,-.5,0,.3,.6,9]
    for a,b in zip(bins,bins[1:]):
        v=[(at(r['N'],T,0),r) for r in Q if r['P'] and r['P'][0][0]<=T]; w=[r['n']-n for n,r in v if a<=S(r['f'],at(r['P'],T,0),n+1)<b]
        if w: print(f'  room for one more set {a:+.1f}..{b:+.1f} %: {len(w):3} runs, later gained a set {sum(x>0 for x in w):3} = {100*sum(x>0 for x in w)/len(w):.0f} %')
R5=[r for r in R if r['sec']==292]; print(len(R5),'five-minute runs')
for T in (135,180,227): tab(T,R5,f'five-minute runs seen at {T} s, set won between then and 292 s')
tab(300,[r for r in R if r['sec']==584],'ten-minute runs seen at 300 s, set won until 584 s'); tab(300,[r for r in R if r['sec']==1168],'twenty-minute runs (Kaggle) seen at 300 s, set won until 1168 s'); tab(590,[r for r in R if r['sec']==1168],'twenty-minute runs seen at 590 s, set won until 1168 s')
tot=[S(r['f'],max(b for _,b in r['P']),r['n']+1) for r in R if r['src'] in ('t8all_1','t8all_2')]
print('\nat the end of 80 desktop five-minute runs, room for one more set:',{k:sum(a<=x<b for x in tot) for k,a,b in (('< -3',-99,-3),('-3..-2',-3,-2),('-2..-1',-2,-1),('-1..0',-1,0),('>0',0,9))})
