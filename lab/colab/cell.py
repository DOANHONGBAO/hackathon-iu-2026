import json,os,sys,time
def call(tool,args,w=60):
    n=f'z{time.time_ns()}'; json.dump(dict(tool=tool,args=args),open(f'req/{n}.tmp','w')); os.rename(f'req/{n}.tmp',f'req/{n}.json'); t=time.time()
    while not os.path.exists(f'req/{n}.out.json') and time.time()-t<w: time.sleep(.5)
    return json.load(open(f'req/{n}.out.json',encoding='utf-8'))
i=json.loads(call('add_code_cell',dict(cellIndex=0,language='python',code=open(sys.argv[1]).read()))['content'][0])['newCellId']; print(str(call('run_code_cell',dict(cellId=i),90))[-1500:])
