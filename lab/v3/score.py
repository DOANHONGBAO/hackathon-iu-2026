import csv,json,sys,zipfile,statistics,random,re,collections
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'bench'))
from validate import check

def verify(job):
    archive,name,key=job
    with zipfile.ZipFile(archive) as z:
        return check(json.loads((D/'cases'/name).read_text()),json.loads(z.read(key)))

def summary(rows):
    n=len(rows)
    a=sum(r['v2_n'] for r in rows); b=sum(r['v3_n'] for r in rows)
    wa=sum(r['v2_wa'] for r in rows); wb=sum(r['v3_wa'] for r in rows)
    win=sum(r['delta']>0 for r in rows); loss=sum(r['delta']<0 for r in rows)
    rng=random.Random(91)
    boot=[]
    for _ in range(5000):
        sub=rng.choices(rows,k=n)
        boot.append(100*(1-sum(r['v3_wa'] for r in sub)/sum(r['v2_wa'] for r in sub)))
    boot.sort()
    return dict(files=n,v2=a,v3=b,delta=b-a,win=win,tie=n-win-loss,loss=loss,
        v2_wa_m2=wa/1e6,v3_wa_m2=wb/1e6,waste_reduction=100*(1-wb/wa),CI=[boot[125],boot[4874]],
        v2_util=100*(1-wa/(9e6*n)),v3_util=100*(1-wb/(9e6*n)),
        v2_valid=sum(r['v2_ok'] for r in rows),v3_valid=sum(r['v3_ok'] for r in rows),
        alternative_selected=sum(r['alternative'] for r in rows))
def main():
    manifest=json.loads((D/'manifest.json').read_text())
    pairs={r['file']:{} for r in manifest}
    assert len(pairs)==300
    jobs=[]; keys=[]
    for i in range(6):
        folder=D/'results'/str(i)
        records=list(map(json.loads,(folder/f'paired_{i}.jsonl').read_text().splitlines()))
        assert len(records)==100
        archive=folder/f'solutions_{i}.zip'
        with zipfile.ZipFile(archive) as z:names=set(z.namelist())
        for r in records:
            name,v=r['file'],r['variant']
            assert r['shard']==i and v not in pairs[name] and v in ['v2','v3'] and r['seed']==1
            pairs[name][v]=r
            key=v+'_'+name
            if key in names and 'check' in r:
                jobs.append((archive,name,key));keys.append(r)
    with ProcessPoolExecutor(4) as p:
        for r,check2 in zip(keys,p.map(verify,jobs,chunksize=4)):
            c=r['check']
            assert check2['valid']==c['valid'] and c['n']==check2['n'] and abs(c['WA']-check2['WA'])<1
            r['verified']=True
    rows=[]
    for m in manifest:
        name=m['file']
        pair=pairs[name]
        assert pair['v2']['threads']==pair['v3']['threads']
        row=dict(file=name,group=m['group'],shard=m['shard'],first=m['first'],threads=pair['v2']['threads'])
        for v,r in pair.items():
            assert all(r[k]==value for k,value in m.items())
            c=r.get('check',{})
            ok='error' not in r and c.get('valid',False) and r['wall']<=120
            if ok:assert r.get('verified')
            row[v+'_ok']=ok; row[v+'_n']=c['n'] if ok else 0
            row[v+'_wa']=c['WA'] if ok else 9000000
            row[v+'_wall']=r['wall'];row[v+'_log']=r.get('solver',{}).get('log','') if not ok else ''
            row[v+'_error']=r.get('error','')
        row['delta']=row['v3_n']-row['v2_n']
        t=pair['v3'].get('trace','')
        row['alternative']=bool(re.search(r'choose n=\d+ i=[1-9]|probe n=\d+ i=[1-9].*?residual=0\.00000',t))
        rows.append(row)
    with (D/'comparison.csv').open('w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    groups={g:summary([r for r in rows if r['group']==g or g=='all']) for g in ['train','synthetic','all']}
    print('verified',len(keys),'threads',collections.Counter(r['threads'] for r in rows))
    print(groups)
    (D/'summary.json').write_text(json.dumps(groups,indent=2))
if __name__=='__main__':main()
