"""Pipeline figure, drawn from real solver output (set_000577; panel 3 uses set_000810)."""
import json,collections,math,random,numpy as np,matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt, matplotlib.patheffects as pe
from matplotlib.patches import FancyBboxPatch,PathPatch,Ellipse
from matplotlib.path import Path
from matplotlib.colors import LinearSegmentedColormap,to_rgb
from shapely.geometry import Polygon as SP,box
from shapely.affinity import translate,rotate,scale as sc
from shapely.ops import unary_union
plt.rcParams['font.family']='Arial'
INK='#1f2430'; MUT='#5b6270'; RED='#d92d3a'
COL=['#f6a5a0','#8fb8e8','#f9c97c','#a5d6a0','#c9b1e6','#7fd0c7','#f4b6d2','#d8c49a','#9fb0c9','#e9df86','#b7d98b','#e8a77c','#a9c7f5','#d4a5b5','#bfe0dc','#cfcfe8']
def load(f):
    o=json.load(open(f'examples/b1_periodic_{f}.json'))['placements']; by=collections.defaultdict(list)
    ids=sorted({p['piece_id'] for p in o},key=lambda s:int(s[5:]))
    for p in o: by[p['set_id']].append((ids.index(p['piece_id']),SP(p['vertices'])))
    return by
A=load('000577'); W=525.9; blk=A[5]; x0=min(g.centroid.x for _,g in blk)-120
blk=[(t,translate(g,-x0,0)) for t,g in blk]
fig=plt.figure(figsize=(13,6.65)); ax=fig.add_axes([0,0,1,1]); ax.set_xlim(0,150); ax.set_ylim(0,76.7); ax.axis('off')
def geo(g,fc,ec='#3a3f4b',lw=.7,z=5,alpha=1,ls='-',stitch=0,clip=None):
    for q in getattr(g,'geoms',[g]):
        if q.is_empty or q.geom_type!='Polygon': continue
        P=Path.make_compound_path(*[Path(np.asarray(r.coords)[:,:2],closed=True) for r in [q.exterior,*q.interiors]])
        a=ax.add_patch(PathPatch(P,fc=fc,ec=ec,lw=lw,zorder=z,alpha=alpha,ls=ls,joinstyle='round'))
        if clip is not None: a.set_clip_path(clip)
        if stitch:
            i=q.buffer(-stitch)
            for r in getattr(i,'geoms',[i]):
                if not r.is_empty and r.area>stitch*stitch*6:
                    l,=ax.plot(*r.exterior.xy,color='white',lw=.75,ls=(0,(3,2)),zorder=z+.1,alpha=.95)
                    if clip is not None: l.set_clip_path(clip)
def put(g,s,x,y): return translate(sc(g,s,s,origin=(0,0)),x,y)
def cloth(x,y,w,h,z=2):
    r=ax.add_patch(PathPatch(Path([(x,y),(x+w,y),(x+w,y+h),(x,y+h),(x,y)],closed=True),fc='#fbf5e9',ec='#b9a98a',lw=1,zorder=z))
    for i in np.arange(x-h,x+w,.55): ax.plot([i,i+h],[y,y+h],color='#efe4cd',lw=.5,zorder=z+.01)[0].set_clip_path(r)
    return r
def panel(x,y,w,h,fc,ec,title,n=None):
    ax.add_patch(FancyBboxPatch((x,y),w,h,boxstyle='round,pad=0,rounding_size=2',fc=fc,ec=ec,lw=1.6,zorder=0))
    tx=x+w/2
    if n:
        ax.add_patch(Ellipse((x+3.1,y+h-3.1),3.6,3.6,fc=ec,ec='none',zorder=3)); ax.text(x+3.1,y+h-3.2,n,color='white',weight='bold',fontsize=15,ha='center',va='center',zorder=4); tx+=1.8
    ax.text(tx,y+h-3.1,title,ha='center',va='center',weight='bold',fontsize=15.5 if n!='4' else 14.5,color=INK)
def arrow(pts,c,lw=4,ls='-',z=6,head=1.5):
    p=np.array(pts,float); d=p[-1]-p[-2]; d/=np.hypot(*d); e=p[-1]-d*head; q=p.copy(); q[-1]=e
    ax.plot(q[:,0],q[:,1],color=c,lw=lw,ls=ls,zorder=z,solid_joinstyle='round',solid_capstyle='butt')
    nrm=np.array([-d[1],d[0]])*head*.75; ax.fill(*np.array([p[-1],e+nrm,e-nrm]).T,color=c,zorder=z,lw=0)
def note(x,y,t,fs=13,c=INK,**k): ax.text(x,y,t,fontsize=fs,color=c,ha=k.pop('ha','center'),va=k.pop('va','center'),linespacing=1.15,zorder=20,**k)
B,G,O,V,S=('#4a86d8','#4fa35a','#e8913a','#8a63c7','#8892a3')
Y,H=33.5,37.5
# ---- input
panel(1,Y,28,H,'#f3f5f9',S,'Đầu vào')
cloth(5.2,60.6,21.3,5.6)
ax.add_patch(PathPatch(Path([(3.6,60.2),(6.0,60.2),(6.0,66.6),(3.6,66.6),(3.6,60.2)],closed=True),fc='#efe2c6',ec='#b9a98a',lw=1,zorder=3))
for yy in (60.2,66.6): ax.add_patch(Ellipse((4.8,yy),2.4,1.1,fc='#f7eedb',ec='#b9a98a',lw=1,zorder=4))
for k in (.62,.28): ax.add_patch(Ellipse((4.8,66.6),2.4*k,1.1*k,fc='none',ec='#b9a98a',lw=.8,zorder=5))
note(16.2,63.4,'Vải 6000 × 1500 mm',13,weight='bold')
cnt=collections.Counter(t for t,_ in blk); first={}
for t,g in blk: first.setdefault(t,g)
items=[]
for t,g in first.items():
    r=g.minimum_rotated_rectangle; c=list(r.exterior.coords); e=max(zip(c,c[1:]),key=lambda a:math.dist(*a)); ang=math.degrees(math.atan2(e[1][1]-e[0][1],e[1][0]-e[0][0]))
    g=rotate(g,90-ang); b=g.bounds; items.append((b[3]-b[1],b[2]-b[0],t,translate(g,-b[0],-b[1])))
items.sort(key=lambda a:-a[0]); s=.0215
rows=[items[:5],items[5:]]; y=45.2
for k,row in enumerate(rows):
    tot=sum(i[1] for i in row)*s; gap=(25-tot)/(len(row)); x=2.6+gap/2; hh=max(i[0] for i in row)*s
    if k==1: y=43.1-hh
    for h,w,t,g in row:
        yy=y if k==0 else y+(hh-h*s)/2
        geo(put(g,s,x,yy),COL[t],stitch=.22); note(x+w*s/2,(y-1.1),f'×{cnt[t]}',11.5,MUT); x+=w*s+gap
note(15,35.4,f'1 bộ: {len(blk)} mảnh, {len(cnt)} loại',13,weight='bold')
# ---- 1 block solver
X1=35; panel(X1,Y,43,H,'#eaf2fd',B,'Xếp khối trên mặt trụ','1')
s=.0158; hb=1500*s; wb=W*s; yb=39.6; xb=X1+4.6
for k in (2,1): ax.add_patch(FancyBboxPatch((xb-.4+k*.9,yb-.4+k*.9),wb+2.2,hb+.8,boxstyle='round,pad=0,rounding_size=.5',fc='#ffffff',ec='#9dbbe6',lw=1,zorder=1+(.1*(2-k))))
ax.add_patch(FancyBboxPatch((xb-.4,yb-.4),wb+2.2,hb+.8,boxstyle='round,pad=0,rounding_size=.5',fc='#fffdf8',ec='#9dbbe6',lw=1.2,zorder=2))
rnd=random.Random(4); J=[]
for t,g in blk:
    b=g.bounds; big=g.area>2e4; q=rotate(g,rnd.uniform(-16,16)); q=translate(q,rnd.uniform(-55,55),rnd.uniform(-60,60)); bb=q.bounds
    q=translate(q,max(0,10-bb[0])-max(0,bb[2]-(W+80)),max(0,10-bb[1])-max(0,bb[3]-1490)); J.append((t,q))
for t,q in J: geo(put(q,s,xb,yb),COL[t],z=3,alpha=.92)
ov=unary_union([J[i][1].intersection(J[j][1]) for i in range(len(J)) for j in range(i)]); ov=ov.buffer(0)
geo(put(unary_union([q for q in getattr(ov,'geoms',[ov]) if q.geom_type=='Polygon' and q.area>150]),s,xb,yb),RED,ec=RED,lw=.4,z=4,alpha=.72)
note(xb+wb/2+1.1,37.0,'nhiều khởi tạo,\ncho phép chồng lấn',12.5)
# cylinder
cx,R=X1+33.3,5.9; e=1.5; yc=41.2; hc=1500*.0146; ph=.30*W
uni=[(t,translate(g,k*W,0)) for t,g in blk for k in (-2,-1,0,1,2)]
win=box(ph,0,ph+W/2,1500); xs=np.linspace(-1,1,80)
def cyl(x,y): th=(x-ph)/(W/2)*math.pi-math.pi/2; return cx+R*math.sin(th), yc+y/1500*hc-e*math.cos(th)
body=np.r_[[(cx+R*u,yc-e*math.sqrt(1-u*u)) for u in xs],[(cx+R*u,yc+hc-e*math.sqrt(1-u*u)) for u in xs[::-1]]]
bp=ax.add_patch(PathPatch(Path(np.vstack([body,body[:1]]),closed=True),fc='#fbf5e9',ec='#5f6b80',lw=1.4,zorder=3))
for t,g in uni:
    q=g.intersection(win)
    for r in getattr(q,'geoms',[q]):
        if r.is_empty or r.geom_type!='Polygon': continue
        c=np.asarray(r.segmentize(8).exterior.coords); geo(SP([cyl(*p) for p in c]),COL[t],z=4,lw=.6)
cm=LinearSegmentedColormap.from_list('s',[(0,(0.1,.15,.25,.50)),(.22,(0.1,.15,.25,.10)),(.42,(1,1,1,.30)),(.6,(1,1,1,0)),(.8,(0.1,.15,.25,.14)),(1,(0.1,.15,.25,.55))])
im=ax.imshow(np.linspace(0,1,256)[None],extent=(cx-R,cx+R,yc-e,yc+hc),aspect='auto',cmap=cm,zorder=6); im.set_clip_path(bp)
ax.set_xlim(0,150); ax.set_ylim(0,76.7)
ax.add_patch(Ellipse((cx,yc+hc),2*R,2*e,fc='#e6ebf4',ec='#5f6b80',lw=1.4,zorder=7)); ax.add_patch(Ellipse((cx,yc+hc),2*R*.8,2*e*.8,fc='#cfd8e6',ec='#8a96aa',lw=.8,zorder=7))
th=np.linspace(math.radians(205),math.radians(335),40); ax.plot(cx+(R+1.4)*np.cos(th),yc-.4+(e+1.1)*np.sin(th),color=B,lw=2.4,zorder=8)
for a,sg in ((205,1),(335,-1)):
    a=math.radians(a); px,py=cx+(R+1.4)*math.cos(a),yc-.4+(e+1.1)*math.sin(a); ax.fill([px,px-sg*.15-.75,px+.75],[py+1.3,py-.1,py-.1],color=B,zorder=8)
note(cx,36.4,'co dần chu vi',12.5)
arrow([(xb+wb+4.6,52),(cx-R-1,52)],B,head=1.6); note((xb+wb+cx-R)/2+1.6,56.0,'tách\nchồng lấn',12.5,weight='bold'); note((xb+wb+cx-R)/2+1.6,48.2,'xoay\ntự do',12.5)
# ---- 2 tiling
X2=84; panel(X2,Y,30,H,'#ebf6ec',G,'Lặp khối','2')
s2=.0150; wx=W*s2; xl=X2+2.6; yl=41.2
cl=cloth(X2+1.6,yl,26.8,1500*s2)
for k in (-1,0,1,2,3):
    for t,g in blk: geo(put(translate(g,k*W,0),s2,xl,yl),COL[t] if k%2 else tuple(.45+.55*v for v in to_rgb(COL[t])),z=4,lw=.6,clip=cl)
core=unary_union([g for _,g in blk]).buffer(45).buffer(-45)
core=SP(max(getattr(core,'geoms',[core]),key=lambda q:q.area).exterior).simplify(3).buffer(8)
geo(put(translate(core,W,0),s2,xl,yl),'none',ec=G,lw=2.8,z=7,clip=cl)
xa=xl+W*s2*1.28; ax.annotate('',(xa+wx,39.7),(xa,39.7),arrowprops=dict(arrowstyle='<->',color=G,lw=2),zorder=9); note(xa+wx/2,37.6,'1 chu kỳ',12.5,weight='bold')
note(X2+15,35.2,'các bản sao tự cài vào nhau',12.5)
# ---- 3 finite sheet
X3=120; panel(X3,Y,29,H,'#fdf1e3',O,'Đưa về tấm vải','3')
D=load('000810'); per=None
lo,hi=5450,6250; s3=.0142; y3=40.9; hh=1500*s3
def ctr(g): return g.representative_point()
import statistics
shift=statistics.median([b[1].bounds[0]-a[1].bounds[0] for a,b in zip(D[9],D[11])])
ideal=[(t,translate(g,shift*n,0)) for r in (9,10) for t,g in D[r] for n in range(3,8) if r+2*n<=23]
final=[(t,g) for k in D for t,g in D[k] if g.bounds[2]>lo]
print('period',shift,'ideal pieces beyond the edge',sum(g.bounds[2]>6000.5 for _,g in ideal),'final',sum(g.bounds[2]>6000.5 for _,g in final))
used=[g for _,g in ideal]
for n,(L,xx,tt) in enumerate(((ideal,X3+2.2,'trước'),(final,X3+18.2,'sau'))):
    wv=(6000-lo)*s3; c=cloth(xx,y3,wv,hh); w=box(lo,0,hi,1500)
    for t,g in L:
        q=g.intersection(w)
        if q.is_empty or q.area<1: continue
        bad=g.bounds[2]>6000.5; moved=n==1 and max((g.intersection(u).area for u in used),default=0)<.6*g.area
        geo(translate(sc(translate(q,-lo,0),s3,s3,origin=(0,0)),xx,y3),'#ff8a80' if bad else '#ffd257' if moved else ['#cdd7e4','#dde4ec','#bccadb'][t%3],ec=RED if bad else '#3a3f4b',lw=1.3 if bad else .6,z=6 if bad else 4)
    ax.plot([xx+wv]*2,[y3-.7,y3+hh+.7],color=INK,lw=2.4,zorder=9); note(xx+wv/2,y3+hh+2.0,tt,13,weight='bold')
arrow([(X3+14,52),(X3+17.6,52)],O,lw=4,head=1.5,z=12)
note(X3+14.5,36.9,'sắp lại hai đầu tấm vải, rồi\nép cả tấm để thử thêm bộ N+1',12.5)
# ---- flow
arrow([(29,52),(X1,52)],S,lw=5,head=2); arrow([(X1+43,52),(X2,52)],B,lw=5,head=2); arrow([(X2+30,52),(X3,52)],G,lw=5,head=2)
arrow([(X3+20,Y+H),(X3+20,74.3),(X1+21,74.3),(X1+21,Y+H)],O,lw=2.8,ls=(0,(4,2)),head=1.6); ax.text(88,74.3,'chưa thêm được bộ N+1: tiếp tục nén khối',fontsize=13,color=INK,ha='center',va='center',zorder=21,bbox=dict(fc='white',ec='none',pad=2.5))
# ---- check + output
panel(X3,16.5,29,11.5,'#f2ecfb',V,'Kiểm tra chính xác','4'); note(X3+14.5,20.3,'số thực 64-bit, khe ≥ 1 mm,\nluôn giữ lời giải hợp lệ',12.5)
arrow([(X3+14.5,Y),(X3+14.5,28)],O,lw=5,head=2)
so=.01727; xo,yo=3.5,2.2; wo,ho=6000*so,1500*so; cloth(xo,yo,wo,ho)
for k in A:
    for t,g in A[k]: geo(put(g,so,xo,yo),COL[t],z=4,lw=.5)
ut=sum(g.area for k in A for _,g in A[k])/9e6
ax.add_patch(PathPatch(Path([(xo,yo),(xo+wo,yo),(xo+wo,yo+ho),(xo,yo+ho),(xo,yo)],closed=True),fc='none',ec=INK,lw=1.8,zorder=9))
note(xo+wo/2,30.6,f'Đầu ra: sơ đồ cắt {len(A)} bộ hoàn chỉnh, sử dụng {100*ut:.1f}% vải'.replace('.',','),16,weight='bold')
arrow([(X3,22.2),(xo+wo+.6,22.2)],V,lw=5,head=2)
# legend
for i,(fc,ec,ls,t) in enumerate([(RED,RED,'-','phần đang chồng lấn'),('#ff8a80',RED,'-','mảnh nhô ra khỏi vải'),('#ffd257','#3a3f4b','-','mảnh được sắp lại'),('none',G,'-','một khối (chu kỳ lặp)')]):
    yy=13.6-i*3.6; ax.add_patch(FancyBboxPatch((X3+2,yy-1),3.2,2,boxstyle='round,pad=0,rounding_size=.4',fc=fc,ec=ec,lw=2,alpha=.8 if i==0 else 1,zorder=3)); note(X3+6.6,yy,t,13,ha='left')
print(len(A),ut)
fig.savefig('reports/fig_pipeline.png',dpi=300); fig.savefig('reports/fig_pipeline.pdf')
