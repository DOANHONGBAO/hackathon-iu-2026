"""python push.py data | smoke | all | status | pull   (needs a Kaggle sign-in; everything is uploaded as PRIVATE)"""
import json, os, re, shutil, subprocess, sys
H = os.path.dirname(os.path.abspath(__file__)); R = os.path.dirname(H); K = os.path.join(R, 'tools/venv/Scripts/kaggle.exe'); ENV = dict(os.environ, PYTHONUTF8='1')
# Accounts 1-3, as the user asked. Tokens are read from the other project's file at run time, only for this process; never printed or copied.
# ACC=1|2|3 in the environment picks the account.
TXT = open('D:/NCKH/DEEPFAKE/experiments/ffpp_mesorch_baseline/apikaggle.txt', encoding='utf-8').read(); ACC = int(os.environ.get('ACC', 1))
ENV['KAGGLE_API_TOKEN'] = re.search(r'KGAT_\S+', TXT[TXT.index(f'acc{ACC}:'):TXT.index(f'acc{ACC + 1}:')])[0]
def kg(*a): r = subprocess.run([K, *a], capture_output=True, text=True, encoding='utf-8', env=ENV); print(re.sub(r'KGAT_\S+', 'KGAT_***', (r.stdout + r.stderr).strip())[-1500:]); return r.stdout + r.stderr
U = re.search(r'username:\s*(\S+)', subprocess.run([K, 'config', 'view'], capture_output=True, text=True, encoding='utf-8', env=ENV).stdout)[1]
def bundle():
    D = os.path.join(H, 'dataset'); shutil.rmtree(D, ignore_errors=True); os.makedirs(D)
    shutil.copytree(f'{R}/solver', f'{D}/solver', ignore=shutil.ignore_patterns('target', 'build.sh')); shutil.copy(f'{R}/bench/validate.py', D)
    shutil.copytree(f'{R}/data/extracted/ITHackathon-main/train', f'{D}/train'); return D
def kernel(name, shard, limit):
    D = os.path.join(H, 'out', name); os.makedirs(D, exist_ok=True); s = open(f'{H}/kernel/bench.py', encoding='utf-8').read()
    open(f'{D}/bench.py', 'w', encoding='utf-8').write(re.sub(r'SHARD, SHARDS, LIMIT = [^#]*', f'SHARD, SHARDS, LIMIT = {shard}, 6, {limit}          ', s))
    json.dump(dict(id=f'{U}/{name}', title=name, code_file='bench.py', language='python', kernel_type='script', is_private=True, enable_gpu=False, enable_tpu=False, enable_internet=True, dataset_sources=[f'{U}/perinest-bench'], competition_sources=[], kernel_sources=[]), open(f'{D}/kernel-metadata.json', 'w'))
    kg('kernels', 'push', '-p', D)
c = sys.argv[1]
if c == 'bundle': print(bundle()); sys.exit()
N = [f'perinest-shard-{i}' for i in range(6)]
if c == 'data': D = bundle(); json.dump(dict(title='perinest-bench', id=f'{U}/perinest-bench', licenses=[dict(name='other')]), open(f'{D}/dataset-metadata.json', 'w')); kg('datasets', 'create', '-p', D, '--dir-mode', 'zip')
if c == 'smoke': kernel('perinest-smoke', 0, 2)
if c == 'all': [kernel(N[i], i, 0) for i in (2 * ACC - 2, 2 * ACC - 1)]   # two shards per account
if c == 'status': [kg('kernels', 'status', f'{U}/{n}') for n in N[2 * ACC - 2:2 * ACC]]
if c == 'pull': [kg('kernels', 'output', f'{U}/{n}', '-p', f'{H}/results/{n}') for n in N[2 * ACC - 2:2 * ACC]]
if c == 'list': kg('config', 'view'); kg('kernels', 'list', '--mine', '--sort-by', 'dateRun', '--page-size', '12'); kg('datasets', 'list', '--mine', '--search', 'perinest')
if c == 'ds': kg('datasets', 'status', f'{U}/perinest-bench'); kg('datasets', 'files', f'{U}/perinest-bench', '--page-size', '5'); kg('datasets', 'list', '--mine', '--search', 'perinest')
if c == 'st': kg('kernels', 'status', f'{U}/{sys.argv[2]}')
if c == 'get': kg('kernels', 'output', f'{U}/{sys.argv[2]}', '-p', f'{H}/results/{sys.argv[2]}', '-o')
