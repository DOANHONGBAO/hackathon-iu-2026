# the 80 desktop five-minute runs of the stable version (t8all_1, t8all_2): seconds and gain of every stage
import re,json,glob,sys,numpy as np; sys.path.insert(0,'lib'); import tmpl
O=[]
for d in ('t8all_1','t8all_2'):
    for p in glob.glob(d+'/*.txt'):
        j=json.loads(open(p,encoding='utf-8',errors='replace').read().strip().splitlines()[-1]); A=tmpl.load('../../data/extracted/ITHackathon-main/train/'+j['file'])['area']; u=100*A/9e6
        ev=[(float(m[1]),m[2]) for x in j['log'].split(';') if (m:=re.match(r'\s*([\d.]+)s (.*)',x))]
        t_st=next(t for t,x in ev if x.startswith('stage1')); ends=0; last=None; hop=0; prev=t_st; ne=nw=late=0
        for t,x in ev:
            if t<=t_st: continue
            if x.startswith('ends n='): last=t; prev=t; ne+=1; continue
            if last is not None: ends+=t-last; prev=t
            elif x.startswith('round'): hop+=t-prev; prev=t
            if '(ends)' in x: nw+=1; late+=1
            last=None if x.startswith(('n=','round')) or 'too long' in x else last
        if last is not None: ends+=j['sec']-last
        n=lambda f:max([int(re.search(r'n=(\d+)',x)[1]) for t,x in ev if re.match(r'(shelves )?n=\d+',x) and f(t,x)],default=0)
        blk=lambda x:max(float(v) for v in re.findall(r'k\d+ ([\d.]+)%',x))
        B=[(t,blk(x)) for t,x in ev if x.startswith(('stage1','round')) and '%' in x]
        n0=n(lambda t,x:'shelves' in x); n1=n(lambda t,x:t<=t_st+1.5 and '(ends)' not in x)
        # tiling alone with the final block (no end stage): floor of what fits
        nt=max(n1,n(lambda t,x:'exact tiling' in x)); O.append([t_st,hop,ends,j['sec']-t_st-hop-ends,ne,nw,n0*u,n1*u,nt*u,j['n']*u,n0,n1,nt,j['n'],B[0][1],B[-1][1]]+[ (max(b for t,b in B if t<=T)) for T in (135,180,230)])
O=np.array(O); m=O.mean(0); s=O.sum(0)/2
print('runs',len(O)); print('seconds: starts %.0f, hopping %.0f, ends %.0f, rest %.0f; end tries per run %.2f, wins %.2f'%tuple(m[:6])); print('runs with any end try',(O[:,4]>0).mean())
print('score after shelves %.2f, first tiling after the starts %.2f, best plain tiling %.2f, end %.2f'%tuple(m[6:10])); print('sets per 40 files',s[10:14])
print('block: after starts %.2f, final %.2f; at 135/180/230 s'%tuple(m[14:16]),m[16:].round(2))
