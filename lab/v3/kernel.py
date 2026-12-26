import os,sys,shutil,hashlib,json,subprocess,time,math
from pathlib import Path
SHARD = -1
SEC=112
SEED=1
TH=min(4,os.cpu_count() or 1)
folder=next(Path('/kaggle/input').rglob('paired_manifest.json')).parent
records=[r for r in json.loads((folder/'paired_manifest.json').read_text()) if r['shard']==SHARD]
assert len(records)==50
for r in records:
    assert hashlib.sha256((folder/'cases'/r['file']).read_bytes()).hexdigest()==r['sha256']
print('shard',SHARD,'threads',TH,'cases',len(records),flush=True)
try: from shapely import STRtree
except ImportError: subprocess.run([sys.executable,'-m','pip','install','-q','shapely>=2'],check=True)
sys.path.insert(0,str(folder))
from validate import check
build=Path('/tmp/solver')
shutil.copytree(folder/'solver',build)
subprocess.run('set -eo pipefail; curl -fsSL --retry 3 https://sh.rustup.rs | sh -s -- -y -q --profile minimal --default-toolchain nightly-2026-12-16',shell=True,executable='/bin/bash',check=True)
subprocess.run([str(Path.home()/'.cargo/bin/cargo'),'build','--release','--locked','--features','simd','-q'],cwd=build,env=dict(os.environ,RUSTFLAGS='-C target-cpu=native'),check=True)
exe=build/'target/release/rapxep'
layouts=Path('/kaggle/working/layouts')
layouts.mkdir(exist_ok=True)
with open(f'/kaggle/working/paired_{SHARD}.jsonl','w') as log:
    for k,r in enumerate(records):
        f=folder/'cases'/r['file']
        inp=json.loads(f.read_text())
        for variant in (['v2','v3'] if r['first']=='v2' else ['v3','v2']):
            dest=layouts/(variant+'_'+f.name)
            cmd=[exe,f,'--mode','periodic','--seed',str(SEED),'--threads',str(TH),'--time',str(SEC),'--out',dest]
            if variant=='v3':cmd.append('--v3')
            row=dict(r,variant=variant,threads=TH,seed=SEED)
            start=time.monotonic()
            try:
                proc=subprocess.run(cmd,capture_output=True,text=True,timeout=145)
                row['wall']=round(time.monotonic()-start,4)
                row['trace']=proc.stderr[-6000:]
                proc.check_returncode()
                row['solver']=json.loads(proc.stdout)
                c=check(inp,json.loads(dest.read_text()))
                if not math.isfinite(c['mingap']):c['mingap']=None
                row['check']=c
                assert c['n']==row['solver']['n']
            except Exception as ex:
                row['error']=str(ex)[:400]
                row.setdefault('wall',round(time.monotonic()-start,4))
            print(json.dumps(row,allow_nan=False),file=log,flush=True)
            print(k+1,variant,f.name,row.get('check',{}).get('n'),row['wall'],row.get('error',''),flush=True)
shutil.make_archive('/kaggle/working/solutions_'+str(SHARD),'zip',layouts)
for f in layouts.glob('*.json'):f.unlink()
layouts.rmdir()
