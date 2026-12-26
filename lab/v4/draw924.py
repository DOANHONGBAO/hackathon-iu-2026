import json,sys,numpy as np
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon as Pg, Patch
from shapely.geometry import Polygon
plt.rcParams['font.family']='Segoe UI'
I=json.load(open('data/extracted/ITHackathon-main/train/set_000924.json')); O=json.load(open('work/v4/t8/000924.json'))['placements']
C={'piece2':'#2a78d6','piece9':'#eb6834','piece6':'#1baf7a','piece3':'#eda100','piece5':'#eda100'}; small='#4a3aa7'
N=[('piece2','Mảnh cong lớn, 407 × 164 mm (3 mảnh/bộ)'),('piece9','Mảnh cong vừa, 389 × 123 mm (3)'),('piece6','Mảnh cong, 389 × 133 mm (1)'),('piece3','Dải dài, khoảng 345–385 mm (2)'),(None,'Mảnh nhỏ (11)')]
W=float(sys.argv[2])
f,ax=plt.subplots(2,1,figsize=(13,8.6),height_ratios=[1500/6000*13,4.0],layout='constrained'); f.set_facecolor('white')
def draw(a,x0,x1,lw):
    a.set_facecolor('#e9e7e1')
    for p in O: a.add_patch(Pg(p['vertices'],fc=C.get(p['piece_id'],small),ec='white',lw=lw))
    a.set_xlim(x0,x1); a.set_ylim(0,1500); a.set_aspect('equal'); a.tick_params(labelsize=9,length=0,colors='#52514e')
    for s in a.spines.values(): s.set_color('#52514e')
draw(ax[0],0,6000,.25); draw(ax[1],2000,2000+3*W,.6)
ax[0].set_title('File 000924: 24 bộ, dùng 82,83% tấm vải 6000 × 1500 mm',loc='left',fontsize=14,fontweight='bold',color='#0b0b0b')
ax[1].set_title(f'Phóng to đoạn giữa: ba khối lặp, mỗi khối 2 bộ, dài {W:.0f} mm',loc='left',fontsize=12,color='#0b0b0b')
ax[0].axvspan(2000,2000+3*W,fc='none',ec='#0b0b0b',lw=1.8)
f.legend(handles=[Patch(fc=C.get(k,small),label=t) for k,t in N]+[Patch(fc='#e9e7e1',ec='#52514e',label='Vải bỏ')],loc='outside lower center',ncol=3,frameon=False,fontsize=10)
f.savefig(sys.argv[1],dpi=200)
