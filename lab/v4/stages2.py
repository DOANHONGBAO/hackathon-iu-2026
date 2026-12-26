# sets won after the starts: could the best block of the start stage already have carried them? and hopping seconds spent in runs that never win a set
import re,json,glob,sys,numpy as np; sys.path.insert(0,'lib'); import tmpl
w=a=b=c=0; late=[]; dead=0; pts=0; T=[]
for d in ('t8all_1','t8all_2'):
    for p in glob.glob(d+'/*.txt'):
        j=json.loads(open(p,encoding='utf-8',errors='replace').read().strip().splitlines()[-1]); A=tmpl.load('../../data/extracted/ITHackathon-main/train/'+j['file'])['area']; L=j['log']
        s1=max(float(v) for v in re.findall(r'k\d+ ([\d.]+)%',re.search(r'stage1 ([^;]*)',L)[1])); W=[(float(t),int(n)) for t,n in re.findall(r'([\d.]+)s n=(\d+) \(ends\)',L)]; O=[(float(t),int(n)) for t,n in re.findall(r'([\d.]+)s n=(\d+)(?! \((?:ends|exact))',L)]
        T+= [t for t,_ in W]; dead+= not W
        for t,n in W:
            r=100*(9e4*s1/A/n-1); w+=1; a+= r>=.2; b+= 0<=r<.2; c+= r<0; pts+=100*A/9e6*(r<0)/80
        late+=O
print('end wins',w,'| start block had room >= .2 %:',a,', 0-.2 %:',b,', no room (needed the improvement):',c,'| score of the last group %.2f'%pts); print('runs without any end win',dead,'of 80'); print('win times: before 120 s',sum(t<120 for t in T),', 120-180',sum(120<=t<180 for t in T),', 180-240',sum(180<=t<240 for t in T),', after 240',sum(t>=240 for t in T)); print('other later wins',[x for x in late if x[0]>88])
