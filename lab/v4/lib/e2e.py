import skel,json,sys,subprocess,os,re,time,tmpl
f,sec,th=sys.argv[1],int(sys.argv[2]),sys.argv[3]; p=f'../../../data/extracted/ITHackathon-main/train/set_{f}.json'; G=tmpl.load(p); L,x=skel.starts(p,6,3,chains=4,top=2); print(f,x); json.dump([dict(k=z['k'],w=z['w'],pls=z['pls']) for z in L],open('_l.json','w'))
E=dict(os.environ,BIG='0.12,0.78,1',PAT='10',SZLO='0.02',SZHI='0.1',BIGMV='0.7',EDGE='1',SIMPL='0.0002',VAC='0.3',VACLP='1')
for a in ('lib','no'):
    e=dict(E,ONLYBLK='_b.json'); e.update(dict(LIB='_l.json') if a=='lib' else {}); r=subprocess.run(['../v4lib.exe',p,'--mode','periodic','--time',str(sec),'--threads',th,'--seed','3','--sym','--coarse','0,90,180,270','--compact','--fast','--race','--out','_o.json'],capture_output=True,text=True,env=e,timeout=sec+40)
    print(a,[round(b['k']*G['area']/b['w']/15,2) for b in json.load(open('_b.json'))][:4],(r.stdout+r.stderr)[-230:].replace('\n',' ')); os.remove('_b.json')
