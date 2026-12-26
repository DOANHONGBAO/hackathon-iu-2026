import sys,importlib.util,numpy as np
def load(d): s=importlib.util.spec_from_file_location('m'+d,f'../{d}/skel.py'); m=importlib.util.module_from_spec(s); s.loader.exec_module(m); return m
sys.path.insert(0,'../s2'); A,B=load('s2'),load('s5'); T7=(-9.,-6.,-3.,0.,3.,6.,9.)
for f in sys.argv[1:]:
    for n,m in (('ceil 4 mm',A),('round 3 mm',B)): L,x=m.starts(f'../../../../data/extracted/ITHackathon-main/train/set_{f}.json',7,1,chains=6,top=4,tilts=T7); print(f,n,x['dens'],x['steps'],flush=True)
