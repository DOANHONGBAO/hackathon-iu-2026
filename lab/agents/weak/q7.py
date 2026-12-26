# carry test on real block sequences: older block 25 s, last block 25 s, ends carried over (6) or not (0); q7.py EXE file-tag ...
import json,subprocess,re,os,sys
exe=os.path.abspath(sys.argv[1])
for ft in sys.argv[2:]:
    f=ft.split('-')[0]; b='agents/weak/full/set_%s.blk'%ft; w=json.load(open(b))[0]['w']
    c=[(r,(json.load(open(b+'.%d'%r))[0]['w']/w-1)*100) for r in range(1,12) if os.path.exists(b+'.%d'%r)]
    c=[x for x in c if x[1]>0.02]
    if not c: print(ft,'no older block'); continue
    r,m=c[-1]
    for k in ('0','6'):
        e=dict(os.environ,BLK1=b+'.%d'%r,NCARRY=k,CMPLOG='1')
        p=subprocess.run([exe,'data/extracted/ITHackathon-main/train/set_%s.json'%f,'--mode','ends','--blocks',b,'--method','pool2','--margins',str(m+0.03),'--time','50','--threads','4','--seed','1','--out','agents/weak/eo_c.json'],env=e,capture_output=True,text=True,errors='ignore')
        t=p.stderr+p.stdout; open('agents/weak/cz_%s_%s.txt'%(k,ft),'w').write(t)
        a,_,s=t.partition('SECOND')
        o1=min([float(x) for x in re.findall(r'over ([-\d.]+)',a)] or [999])
        ov=[(float(x),float(y)) for x,y in re.findall(r'\n\s+([\d.]+)s (?!NEAR)[^\n]*over ([-\d.]+)',s)]
        L=json.loads(re.findall(r'\{.*\}',t)[-1])['l']
        print(ft,'round',r,'block %.1f mm shorter over the fabric'%(L*m/100),'carry',k,'first stage',o1,'after 1/3/8/15/25 s',[min([y for x,y in ov if x<=q] or [999]) for q in (1,3,8,15,25)],'seams',re.findall(r'(\d+) seams fit in ([\d.]+)s',s),'ok' if '"ok":true' in t else '',flush=True)
