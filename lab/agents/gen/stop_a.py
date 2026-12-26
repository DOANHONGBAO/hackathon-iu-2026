import json,os,time,sys
sys.path.insert(0,'.')
def call(tool,args,n,w=60):
    json.dump(dict(tool=tool,args=args),open(f'req/{n}.tmp','w')); os.rename(f'req/{n}.tmp',f'req/{n}.json'); t=time.time()
    while not os.path.exists(f'req/{n}.out.json') and time.time()-t<w: time.sleep(.5)
    return json.load(open(f'req/{n}.out.json',encoding='utf-8'))
q=f'q{int(time.time())}'
c='import subprocess\nprint(subprocess.run("pkill -f /content/gen_b/run8.p[y]; pkill -f /content/gen_b/v4/target/release/rapxe[p]; sleep 4; ps -ef | grep -E \'next|run[0-9]|cargo\' | grep -v grep | cut -c1-100", shell=True, capture_output=True, text=True).stdout)'
i=json.loads(call('add_code_cell',dict(cellIndex=1,language='python',code=c),q+'a')['content'][0])['newCellId']; print(str(call('run_code_cell',dict(cellId=i),q+'b'))[-600:])
