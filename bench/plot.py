"""Sparrow + N+1 against SPaDe v4 on one file. Usage: python bench/plot.py 000913 OUT.png"""
import json,sys
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
f=sys.argv[1]; R={}
for l in open('bench/bench1.jsonl'):
    r=json.loads(l)
    if r['file']==f'set_{f}.json': R[r['mode']]=r
for l in open('bench/v4/v4_5p_may_ban_8_luong.jsonl'):
    r=json.loads(l)
    if r['file']==f'set_{f}.json': R['v4']=r
fig,ax=plt.subplots(2,1,figsize=(12,7))
for a,(m,t) in zip(ax,[('b1_warm','Sparrow + N+1, 2 phút'),('v4','SPaDe v4, 5 phút')]):
    o=json.load(open(f'examples/{m}_{f}.json'))['placements']; ids=sorted({p['piece_id'] for p in o}); cm=plt.get_cmap('tab20')
    for p in o: a.add_patch(Polygon(p['vertices'],fc=cm(ids.index(p['piece_id'])%20),ec='black',lw=.3))
    a.set_xlim(0,6000);a.set_ylim(0,1500);a.set_aspect('equal');c=R[m.replace('b1_','')]['check'];a.set_title(f"{t}: {c['n']} bộ, dùng {f"{100*c['util']:.1f}".replace('.',',')}% vải (set_{f}, 6000 × 1500 mm)",fontsize=11);a.tick_params(labelsize=8)
fig.tight_layout();fig.savefig(sys.argv[2],dpi=170)
