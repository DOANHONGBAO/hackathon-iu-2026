import json,os,sys,time,re,base64,lzma,hashlib
def call(tool,args,w=60):
    n=f'z{time.time_ns()}'; json.dump(dict(tool=tool,args=args),open(f'req/{n}.tmp','w')); os.rename(f'req/{n}.tmp',f'req/{n}.json'); t=time.time()
    while not os.path.exists(f'req/{n}.out.json') and time.time()-t<w: time.sleep(.5)
    return json.load(open(f'req/{n}.out.json',encoding='utf-8'))
i=json.loads(call('add_code_cell',dict(cellIndex=0,language='python',code=open('c_get.py').read()))['content'][0])['newCellId']
for r in range(6):
    o=json.loads(call('run_code_cell',dict(cellId=i),90)['content'][0]); s=''.join(x for c in o['outputs'] for x in c.get('text',[]))
    m=re.search(r'B64\[([^\]]+)\]',s); print(re.sub(r'B64\[[^\]]*\]','<binary>',s)[-700:])
    if m:
        b=lzma.decompress(base64.b64decode(re.sub(r'\s','',m[1]))); open('rapxep_linux','wb').write(b); print(len(b),hashlib.sha256(b).hexdigest()); break
    time.sleep(12)
