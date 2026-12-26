# carry test: 25 s on an older block of the same run, 25 s on the last one, with / without carrying the ends over
import json,glob,subprocess,re,os
for f in ('000257','000588'):
    b='agents/weak/full/set_%s-w7.blk'%f; last=json.load(open(b)); w=last[0]['w']
    c=[]
    for r in range(1,9):
        if os.path.exists(b+'.%d'%r):
            o=json.load(open(b+'.%d'%r))[0]['w']; m=(o/w-1)*100
            c.append((r,round(m,3)))
    print(f,'rounds and % longer than the last',c,flush=True)
    c=[x for x in c if x[1]>0.02]
    if not c: continue
    r,m=c[-1]
    for k in ('6',):
        e=dict(os.environ,BLK1=b+'.%d'%r,NCARRY=k,CMPLOG='1')
        p=subprocess.run([os.path.abspath('agents/weak/w9.exe'),'data/extracted/ITHackathon-main/train/set_%s.json'%f,'--mode','ends','--blocks',b,'--method','pool2','--margins',str(m+0.03),'--time','50','--threads','4','--seed','1','--out','agents/weak/eo_c.json'],env=e,capture_output=True,text=True,errors='ignore')
        t=p.stderr+p.stdout; open('agents/weak/cy_%s_%s.txt'%(k,f),'w').write(t)
        a,_,s=t.partition('SECOND')
        o1=[float(x) for x in re.findall(r'over ([-\d.]+)',a)]
        ov=[(float(x),float(y)) for x,y in re.findall(r'\n\s+([\d.]+)s [^\n]*over ([-\d.]+)',s)]
        cr=re.findall(r'CARRY[^\n]*',s)
        print(f,'round',r,'margin',round(m+.03,3),'carry',k,'first stage ends at',min(o1 or [999]),'then after 1/3/8/15/25 s',[min([y for x,y in ov if x<=q] or [999]) for q in (1,3,8,15,25)],len([x for x in cr if '->' in x.split('over')[0].replace('-> over','')]),'of',len(cr),'carried', '"ok":true' in t,flush=True)
