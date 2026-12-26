import sys,collections
C=collections.OrderedDict((k,[0,0.,0,0.]) for k in ('failed','nothing moved','only small moved','large moved'))
for mv in ('0','1','2','all'):
    C={k:[0,0.,0,0.] for k in ('failed','nothing moved','only small moved','large moved')}
    for l in open(sys.argv[1]):
        t=l.split()
        if 'PRB' not in t: continue
        t=t[t.index('PRB'):]
        if mv!='all' and t[1]!=mv: continue
        if t[3]=='fail': c=C['failed']; c[0]+=1; c[1]+=float(t[5]); continue
        big,any_,db=float(t[9]),float(t[11]),float(t[15])
        c=C['large moved' if big>=40 else 'only small moved' if any_>=40 else 'nothing moved']
        c[0]+=1; c[1]+=float(t[5])+float(t[7])
        if db<-.0005: c[2]+=1; c[3]-=db
    n=sum(c[0] for c in C.values()); T=sum(c[1] for c in C.values()); G=sum(c[3] for c in C.values())
    print('move',mv,'n',n,'secs %.0f'%T,'gain %.2f%%'%G)
    for k,c in C.items():
        if c[0]: print('  %-17s tries %3.0f%% time %3.0f%% new best %3d gain share %3.0f%%  gain/100 s %.2f'%(k,100*c[0]/n,100*c[1]/T,c[2],100*c[3]/max(G,1e-9),100*c[3]/c[1]))
