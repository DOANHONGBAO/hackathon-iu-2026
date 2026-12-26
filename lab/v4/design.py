# two-level design for ten settings of SPaDe on the 20 files of rand20: 320 five-minute runs in two halves; every pair of settings stays separable -> kaggle/real/bench_ideas44.py
import itertools,json,numpy as np
F=['QUICK','CAP','HOPAT','HOPM','ENDS','TIRED','HTEMP','SIZE','BIGMV','KICK']; files=open('kaggle/rand20.txt').read().split(); assert len(files)==20
B=np.array(list(itertools.product((-1,1),repeat=7))); a,b,c,d,e,f,g=B.T; D=np.stack([a,b,c,d,e,f,g,a*b*c*g,b*c*d*e,a*c*d*f],1)
P=list(itertools.combinations(range(10),2)); X=np.hstack([D]+[D[:,[i]]*D[:,[j]] for i,j in P]); G=X.T@X-128*np.eye(X.shape[1]); print('largest overlap between two effects',abs(G).max())
def model(rows,fi,pairs):
    M=[D[rows]]+([D[rows][:,[i]]*D[rows][:,[j]] for i,j in P] if pairs else [])+[np.eye(20)[fi]]; return np.hstack(M)
best=None
for s in range(300):
    r=np.random.default_rng(s); rows=np.concatenate([r.permutation(128) for _ in range(3)])[:320]; fi=np.concatenate([r.permutation(20) for _ in range(16)])
    se=[np.sqrt(np.diag(np.linalg.pinv((M:=model(rows[:n],fi[:n],p)).T@M))[:k]).max() for n,p,k in ((160,False,10),(320,True,55))]
    if best is None or sum(se)<best[0]: best=(sum(se),se,rows,fi)
_,se,rows,fi=best; sd=.42; print('standard error of an effect (low to high) for a run-to-run spread of .42: main effects after half %.3f, all effects after everything %.3f'%(2*sd*se[0],2*sd*se[1]))
J=[(files[f],[int(x) for x in D[r]],100+i) for i,(r,f) in enumerate(zip(rows,fi))]; json.dump(dict(factors=F,jobs=J),open('work/v4/design44.json','w'))
t=open('kaggle/real/bench_ideas40.py').read(); i=t.index("SET = "); k=t.index("E = {'BIG'"); h=t.index("for f in mine:")
new=f"""LEVEL = {{'QUICK': ({{}}, {{'QUICK': '1'}}), 'CAP': ({{}}, {{'HCAP': '25,15', 'HDBL': '0.3'}}), 'HOPAT': ({{}}, {{'HOPAT': '0.15'}}), 'HOPM': ({{}}, {{'HOPM': '1.5'}}), 'ENDS': ({{}}, {{'SP1': '0.5', 'TEND': '0.15'}}),
         'TIRED': ({{}}, {{'TIRED': '4'}}), 'HTEMP': ({{}}, {{'HTEMP': '0.005'}}), 'SIZE': ({{}}, {{'SZHI': '0.2'}}), 'BIGMV': ({{}}, {{'BIGMV': '0.35'}}), 'KICK': ({{}}, {{'KICK': '0.01', 'CHAIN': '5'}})}}
JOBS = {json.dumps(J)}
"""
loop='''todo = [j for h in SEEDS for j in JOBS[160 * h:160 * h + 160]][SHARD::SHARDS]; print(len(todo), 'runs', flush=True)
cpu = (re.findall(r'model name\\s*: (.*)', open('/proc/cpuinfo').read()) or ['?'])[0]
for f, x, seed in todo:
    path = f'{root}/tests/{f}'; F = tmpl.load(path); env = {}
    for (k, l), v in zip(LEVEL.items(), x): env.update(l[v > 0])
    r = dict(file=f, seed=seed, x=x, shard=SHARD, cpu=cpu)
    try:
        if os.path.exists('/tmp/s.json'): os.remove('/tmp/s.json')
        p = subprocess.run([exe, path, '--mode', 'periodic', '--time', str(SEC), '--threads', str(TH), '--seed', str(seed), '--sym', '--coarse', '0,90,180,270', '--compact', '--fast', '--race', '--ends', '--out', '/tmp/o.json'], capture_output=True, text=True, timeout=SEC + 90, env=dict(os.environ, **{**E, 'SAVEBLK': '/tmp/s.json', **env}))
        j = json.loads(p.stdout.strip().splitlines()[-1]); r.update(n=j['n'], util=j['util'], log=j['log'])
        b = json.load(open('/tmp/s.json')); r['dens'] = [(y['k'], round(y['k'] * F['area'] / y['w'] / 1500, 5)) for y in b][:6]
        r['valid'] = '"valid": true' in subprocess.run([sys.executable, f'{root}/validate.py', path, '/tmp/o.json'], capture_output=True, text=True).stdout
    except Exception as e: r['error'] = repr(e)[:300]
    out.write(json.dumps(r) + '\\n'); out.flush(); say(f, seed, r.get('n'), r.get('dens', [None])[0], r.get('valid'), r.get('error', ''))
'''
t='# Ten settings changed at the same time (design.py): which matter and which influence each other; SEEDS = halves\n'+t[t.index('\n')+1:i]+new+t[k:h]+loop; open('kaggle/real/bench_ideas44.py','w',encoding='utf-8',newline='\n').write(t); compile(t,'b','exec')
