# which small pieces fit into holes of the interior pattern? raster 1 mm, window of one period (+margin), free = distance >= 1 mm to others
import json,sys,numpy as np
from scipy import fft, ndimage
from PIL import Image, ImageDraw
from shapely.geometry import Polygon
from shapely import affinity
def ras(poly,w,h,ox,oy,s=1):
    im=Image.new('L',(w,h)); ImageDraw.Draw(im).polygon([((x-ox)*s,(y-oy)*s) for x,y in poly.exterior.coords],fill=1,outline=1); return np.asarray(im,bool)
for fid,f in [a.split('=') for a in sys.argv[1:]]:
    I=json.load(open(f'data/extracted/ITHackathon-main/train/set_{fid}.json')); B=[Polygon(p['vertices']) for p in I['pieces']]; B=[affinity.translate(b,-b.centroid.x,-b.centroid.y) for b in B]
    bs=json.load(open(f)); b=bs[0]; w=b['w']; W=int(w)+500; H=1500
    occ=np.zeros((H,W),bool)
    for i,r,x,y in b['pls']:
        for k in (-1,0,1,2):
            q=affinity.translate(affinity.rotate(B[i],r,origin=(0,0),use_radians=True),x+k*w,y)
            if q.bounds[2]>-5 and q.bounds[0]<W+5: occ|=ras(q.buffer(0.7),W,H,0,0)
    F=fft.rfft2(occ.astype(np.float32),(fft.next_fast_len(H+520),fft.next_fast_len(W+520)),workers=1)
    out=[]
    for i,p in enumerate(B):
        A=p.area
        if A>9*1500: continue
        best=(1e9,0,0,0); cnt=0
        for a in range(0,180,4):
          for a in ((a,a+180) if A>1500 else (a,)):
            q=affinity.rotate(p,a,origin=(0,0)); x0,y0,x1,y1=q.bounds; pw,ph=int(x1-x0)+2,int(y1-y0)+2
            m=ras(q,pw,ph,x0,y0).astype(np.float32)
            c=fft.irfft2(F*np.conj(fft.rfft2(m,F.shape[:1]+(fft.next_fast_len(W+520),),workers=1)),(F.shape[0],fft.next_fast_len(W+520)),workers=1)[:H-ph,:min(int(w),W-pw)]
            v=c.min(); 
            if v<best[0]: k=np.unravel_index(c.argmin(),c.shape); best=(v,a,k[1]+pw//2,k[0]+ph//2)
        out.append((A/1500,best[0]/A*100,best[1:],i))
    print(fid,'k',b['k'],'w %.1f'%w,' | '.join('%.1fmm:%.0f%%@%d,%d'%(a,max(0,o),k[1],k[2]) for a,o,k,i in sorted(out)),flush=True)
