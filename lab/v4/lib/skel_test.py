import skel,sys,time,json,glob,numpy as np
best={}
for fn in glob.glob('../../../kaggle/real/results/spade-ideas-r32-*/results_*.jsonl'):
    for l in open(fn):
        r=json.loads(l)
        for k,d in r.get('dens',[]): best.setdefault(r['file'],{}).setdefault(k,[]).append(d)
import lanes
for f in sys.argv[2:]:
    p=f'../../../data/extracted/ITHackathon-main/train/set_{f}.json'; s=skel.search(p,float(sys.argv[1]),chains=4); a=s['area']; g=lambda w:200*a/1500/w
    print(f,'pieces',s['n'],'steps per chain',s['steps'],'table %.1f s'%s['table'],'| skeleton: density if the small pieces fit',[round(g(w),1) for w in np.sort(s['w'])],'| SPaDe 5 min best block (k 2): %.1f'%(100*max(best[f].get(2,[0]))),'| greedy push: %.1f'%g(lanes.search(p,2)[1]['best']),flush=True)
