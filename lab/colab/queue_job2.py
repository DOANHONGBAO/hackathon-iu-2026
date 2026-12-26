# queue_job.py PACK.txz NAME RUNFILE : upload a package to the open Colab notebook and run it after everything already running there
import base64,json,time,os,sys
pack,name,run=sys.argv[1:4]; b=base64.b64encode(open(pack,'rb').read()).decode()
c=f'''import base64, io, tarfile, os, subprocess
S = "/content/{name}"; os.makedirs(S, exist_ok=True)
tarfile.open(fileobj=io.BytesIO(base64.b64decode("{b}"))).extractall(S, filter="data")
subprocess.run("pkill -f /content/next.sh", shell=True)
open("/content/next_{name}.sh", "w").write("""while pgrep -f '/content/[a-z_]*/run[a-z0-9_]*.py' > /dev/null; do sleep 3; done
cd /content/{name}/v4 && RUSTFLAGS="-C target-cpu=native" ~/.cargo/bin/cargo build --release --locked --features simd 2>&1 | tail -3
python3 /content/{name}/{run}
""")
subprocess.Popen("nohup bash /content/next_{name}.sh > /content/{name}/run.log 2>&1 &", shell=True)
print(subprocess.run("sleep 1; ps -ef | grep -E 'next|/run' | grep -v grep", shell=True, capture_output=True, text=True).stdout)'''
def call(tool,args,n,w=100):
    json.dump(dict(tool=tool,args=args),open(f'req/{n}.tmp','w')); os.rename(f'req/{n}.tmp',f'req/{n}.json'); t=time.time()
    while not os.path.exists(f'req/{n}.out.json') and time.time()-t<w: time.sleep(.5)
    return json.load(open(f'req/{n}.out.json',encoding='utf-8'))
q=f'q{int(time.time())}'
i=json.loads(call('add_code_cell',dict(cellIndex=1,language='python',code=c),q+'a')['content'][0])['newCellId']; print(str(call('run_code_cell',dict(cellId=i),q+'b'))[-900:])
c2=f'import os, subprocess\nP="/content/{name}/results_colab.jsonl"\nprint(open(P).read() if os.path.exists(P) else "")\nprint(subprocess.run("tail -2 /content/{name}/run.log; uptime", shell=True, capture_output=True, text=True).stdout)'
open('poll_id_'+name,'w').write(json.loads(call('add_code_cell',dict(cellIndex=2,language='python',code=c2),q+'c')['content'][0])['newCellId'])
