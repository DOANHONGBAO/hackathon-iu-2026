import glob,re,sys
L=[l for p in glob.glob(sys.argv[1]) for l in open(p)]; R=[list(map(float,l.split('HOPT ')[1].split())) for l in L if 'HOPT' in l]
print(len(R),'blocks, mean start %.2f, gains'%(sum(r[0] for r in R)/len(R)),[round(sum(r[j]-r[0] for r in R)/len(R),2) for j in range(1,len(R[0]))],'panic',sum('panic' in l for l in L))
n=len(R[0])-1; H=[l for l in L if 'HOP k' in l]; print('tries per hop run',[sum(map(int,re.search(r'tries \[([^\]]+)',l)[1].split(','))) for l in H][:12])
