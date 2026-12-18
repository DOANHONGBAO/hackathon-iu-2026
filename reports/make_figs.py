import json,re,matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
plt.rcParams['font.family']='Times New Roman'; plt.rcParams['font.size']=13
A,B,INK,MUT,GRID='#2a78d6','#eb6834','#0b0b0b','#52514e','#e1e0d9'
R=[json.loads(l) for l in open('bench/bench1.jsonl')]
def ev(mode):
    L=[[(float(t),int(k)) for t,k in re.findall(r'([\d.]+)s (?:start )?n=(\d+)',r['log'])] for r in R if r['mode']==mode]
    t0=max(min(t for t,_ in l) for l in L); T=sorted({t for l in L for t,_ in l if t>=t0}|{t0})
    return T+[113.0],[sum(max(k for a,k in l if a<=t) for l in L) for t in T]+[sum(max(k for _,k in l) for l in L)]
f,ax=plt.subplots(figsize=(7.6,3.5),dpi=220)
for m,c,n,dy in (('periodic',A,'PeriNest (đề tài)',-1),('warm',B,'Sparrow + N+1',-1)):
    T,Y=ev(m); print(m,T[0],Y[0],Y[-1]); ax.step(T,Y,where='post',color=c,lw=2,solid_capstyle='round'); ax.plot(T[0],Y[0],'o',color=c,ms=7,mec='white',mew=1.5)
    ax.plot(113,Y[-1],'o',color=c,ms=7,mec='white',mew=1.5); ax.text(115,Y[-1],f'{n}: {Y[-1]} bộ',va='center',color=INK,fontsize=13)
    if m=='periodic': ax.text(T[0]-1.5,Y[0]+1,f'{__import__("math").ceil(T[0])} giây: {Y[0]} bộ'.replace('.',','),ha='right',va='center',color=INK)
ax.set_xlim(0,113); ax.set_ylim(375,450); ax.set_yticks(range(380,451,20)); ax.set_xticks(range(0,113,20))
ax.set_xlabel('Thời gian chạy mỗi bài (giây)',color=MUT); ax.set_ylabel('Tổng số bộ, 20 file',color=MUT)
ax.grid(axis='y',color=GRID,lw=.8); ax.set_axisbelow(True); ax.tick_params(colors=MUT,length=0)
for s in ('top','right','left'): ax.spines[s].set_visible(False)
ax.spines['bottom'].set_color('#c3c2b7'); f.savefig('reports/fig_thoi_gian.png',bbox_inches='tight'); plt.close(f)
# pipeline
f,ax=plt.subplots(figsize=(7.6,2.25),dpi=220); ax.axis('off'); ax.set_xlim(0,100); ax.set_ylim(0,30)
X=[('1. Xếp khối','1–2 bộ trên\nmặt trụ, nhiều\nkhởi tạo'),('2. Lặp khối','trải dọc vải,\nsửa hai đầu\ntấm vải'),('3. Thử N+1','ép cả tấm khi\nmật độ đã\ngần đủ'),('4. Kiểm tra','số thực 64-bit,\nluôn có lời giải\ndự phòng')]
for i,(h,t) in enumerate(X):
    x=1+i*25.3; ax.add_patch(FancyBboxPatch((x,10),20.5,18.5,boxstyle='round,pad=0,rounding_size=1.2',fc='#eef4fc' if i<3 else '#f4f3ee',ec=A if i<3 else '#8a8983',lw=1.2))
    ax.text(x+10.2,25,h,ha='center',va='center',weight='bold',color=INK,fontsize=13); ax.text(x+10.2,16.8,t,ha='center',va='center',color=INK,fontsize=11.5,linespacing=1.15)
    if i<3: ax.annotate('',(x+25,19.2),(x+20.8,19.2),arrowprops=dict(arrowstyle='-|>',color=MUT,lw=1.3))
ax.plot([61.8,61.8,11.2],[9.6,4.5,4.5],color=MUT,lw=1.3); ax.annotate('',(11.2,9.8),(11.2,4.4),arrowprops=dict(arrowstyle='-|>',color=MUT,lw=1.3))
ax.text(36.5,1.6,'chưa đạt và còn thời gian: tiếp tục nén khối',ha='center',va='center',color=MUT,fontsize=11.5)
f.savefig('reports/fig_quy_trinh.png',bbox_inches='tight')
