# cx.py : run the python code from stdin in a new cell of the open Colab notebook and print its answer
import json,os,sys,time
def call(tool,args,n,w=50):
    json.dump(dict(tool=tool,args=args),open(f'req/{n}.tmp','w')); os.rename(f'req/{n}.tmp',f'req/{n}.json'); t=time.time()
    while not os.path.exists(f'req/{n}.out.json') and time.time()-t<w: time.sleep(.5)
    return json.load(open(f'req/{n}.out.json',encoding='utf-8'))
q=f'c{int(time.time())}'
i=json.loads(call('add_code_cell',dict(cellIndex=2,language='python',code=sys.stdin.read()),q+'a')['content'][0])['newCellId']
r=json.loads(call('run_code_cell',dict(cellId=i),q+'b')['content'][0]); print(''.join(x for o in r['outputs'] for x in o.get('text',o.get('traceback',[]))))
