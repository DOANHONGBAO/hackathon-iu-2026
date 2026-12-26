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
