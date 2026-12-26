import os, re, sys, json, subprocess, concurrent.futures, pathlib
P=pathlib.Path
D=P(__file__).resolve().parent
R=D.parent
def kg(i,*args,timeout=120):
    txt=(R/'apikaggle.txt').read_text(encoding='utf-8-sig')
    token=re.search(r'KGAT_\S+',txt.split(f'acc{i}:')[1].split('acc'+str(i+1)+':')[0])[0]
    env={k:v for k,v in os.environ.items() if not k.startswith('KAGGLE_')}
    env.update(KAGGLE_API_TOKEN=token,PYTHONUTF8='1')
    p=subprocess.run([R/'tools/venv/Scripts/kaggle.exe', *map(str,args)],env=env,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=timeout)
    s=re.sub(r'KGAT_\S+','***',p.stdout+p.stderr)
    if p.returncode: raise RuntimeError((i,args[0],s[-500:]))
    return s
def user(i):
    s=kg(i,'config','view')
    return re.search(r'username:\s*(\S+)',s)[1]
def job(i):
    u=user(i)
    if sys.argv[1]=='check':
        s=kg(i,'kernels','list','--mine','--page-size','5')
        return (i,u!='None',sum('perinest' in x for x in s.splitlines()),u)
    return remote(i,u)
def remote(i,u):
    import shutil
    action=sys.argv[1]
    dataset='perinest-v3-paired300'
    ds=f'{u}/{dataset}'
    if action=='data':
        bundle=D/f'bundle{i}'
        bundle.mkdir()
        (bundle/'solver').mkdir()
        for sub in ('src','vendor'):
            shutil.copytree(D/sub,bundle/'solver'/sub)
        for file in ('Cargo.toml','Cargo.lock'):
            shutil.copy2(D/file,bundle/'solver'/file)
        shutil.copy2(R/'bench/validate.py',bundle)
        records=[r for r in json.loads((D/'manifest.json').read_text()) if r['account']==i]
        assert len(records)==100
        (bundle/'cases').mkdir()
        for rec in records:shutil.copy2(D/'cases'/rec['file'],bundle/'cases'/rec['file'])
        (bundle/'paired_manifest.json').write_text(json.dumps(records))
        (bundle/'dataset-metadata.json').write_text(json.dumps(dict(id=ds,title=dataset,licenses=[dict(name='other')])))
        assert not any(p.suffix in ('.txt','.exe','.env','.key') or b'KGAT_' in p.read_bytes() for p in bundle.rglob('*') if p.is_file())
        return i,kg(i,'datasets','create','-p',bundle,'--dir-mode','zip')[-300:].replace(u,'team')
    if action=='ready':return i,kg(i,'datasets','status',ds)[-250:].replace(u,'team')
    out=[]
    for j in (2*i-2,2*i-1):
        if len(sys.argv)>2 and str(j) not in sys.argv[2:]: continue
        name=f'perinest-v3-pair-{j}'
        ref=f'{u}/{name}'
        folder=D/'kernels'/name
        if action=='launch':
            folder.mkdir(parents=True,exist_ok=True)
            (folder/'run.py').write_text((D/'kernel.py').read_text().replace('SHARD = -1',f'SHARD = {j}'))
            (folder/'kernel-metadata.json').write_text(json.dumps(dict(id=ref,title=name,code_file='run.py',language='python',kernel_type='script',is_private=True,enable_gpu=False,enable_tpu=False,enable_internet=True,dataset_sources=[ds],competition_sources=[],kernel_sources=[])))
            result=kg(i,'kernels','push','-p',folder)
        elif action=='status': result=kg(i,'kernels','status',ref)
        elif action=='pull': result=kg(i,'kernels','output',ref,'-p',D/'results'/str(j),'-o')
        else: raise ValueError(action)
        out.append((j,result[-320:]))
    return i,out

if __name__=='__main__':
    with concurrent.futures.ThreadPoolExecutor(3) as t:
        fs=[t.submit(job,i) for i in (1,2,3)]
        if sys.argv[1]=='check':
            a=[f.result() for f in fs]; print([r[:3] for r in a],len(set(x[-1] for x in a)),'distinct')
        else:
            for f in fs:
                try: print(f.result(),flush=True)
                except Exception as e: print(e,flush=True)

