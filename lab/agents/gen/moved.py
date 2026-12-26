import glob,re,sys
import numpy as np
D=[]
for p in glob.glob(sys.argv[1]):
    for l in open(p):
        m=re.search(r'MOVED ([-\d.]+) ([\d.]+) TRY (\d) (\S+) (\S+) (\S+) (\S+)',l)
        if m: D.append([float(x) for x in m.groups()])
D=np.array(D); print(len(D))
q=D[(D[:,0]>=0)&(D[:,1]<7)]
for lo,hi in ((0,1),(1,3),(3,6),(6,10),(10,15),(15,25),(25,50),(50,100),(100,300),(300,1e9)):
    s=q[(q[:,0]>=lo)&(q[:,0]<hi)]
    if len(s): print(lo,hi,'n',len(s),'same %.2f'%np.mean(abs(s[:,1]-1)<1e-4),'better %.3f'%np.mean(s[:,1]<1-1e-5),'gain %% per try %.4f'%(100*np.mean(np.maximum(0,1-s[:,1]))),'compaction ms %.0f'%(1e3*np.mean(s[:,6]-s[:,5])))
