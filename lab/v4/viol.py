import sys; sys.path.insert(0,'bench'); from compact import Blk
for f in sys.argv[1:]: s=Blk(f); g,e=s.viol(); print(f.split('/')[-1],'min gap',round(1-g,4),'edge overrun',round(float(e),5),'dens',round(s.dens(),2))
