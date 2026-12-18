import json,sys
import matplotlib; matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
f=sys.argv[1]; R={}
for l in open('bench/bench1.jsonl'):
    r=json.loads(l)
    if r['file']==f'set_{f}.json': R[r['mode']]=r
fig,ax=plt.subplots(2,1,figsize=(12,7))
for a,(m,t) in zip(ax,[('warm','Sparrow + N+1'),('periodic','PeriNest')]):
    o=json.load(open(f'examples/b1_{m}_{f}.json'))['placements']; ids=sorted({p['piece_id'] for p in o}); cm=plt.get_cmap('tab20')
    for p in o: a.add_patch(Polygon(p['vertices'],fc=cm(ids.index(p['piece_id'])%20),ec='black',lw=.3))
    a.set_xlim(0,6000);a.set_ylim(0,1500);a.set_aspect('equal');c=R[m]['check'];a.set_title(f"{t}: {c['n']} bộ, dùng {100*c['util']:.1f}% vải (set_{f}, 6000 × 1500 mm)",fontsize=11);a.tick_params(labelsize=8)
fig.tight_layout();fig.savefig(sys.argv[2],dpi=170)
