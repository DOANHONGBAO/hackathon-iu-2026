"""ACC=1|2 python push_real.py data|run|status|pull : v2 vs v3 on 20 garment tests (PRIVATE uploads only).
Tokens are read at run time from the dhbaro project's file, never printed or copied."""
import json, os, re, shutil, subprocess, sys
H = os.path.dirname(os.path.abspath(__file__)); R = os.path.dirname(os.path.dirname(H)); K = os.path.join(R, 'tools/venv/Scripts/kaggle.exe'); ENV = dict(os.environ, PYTHONUTF8='1')
TXT = open('D:/NCKH/DEEPFAKE/experiments/ffpp_mesorch_baseline/apikaggle.txt', encoding='utf-8').read(); ACC = int(os.environ.get('ACC', 1))
ENV['KAGGLE_API_TOKEN'] = re.search(r'KGAT_\S+', TXT[TXT.index(f'acc{ACC}:'):TXT.index(f'acc{ACC + 1}:')])[0]
def kg(*a): r = subprocess.run([K, *a], capture_output=True, text=True, encoding='utf-8', env=ENV); print(re.sub(r'KGAT_\S+', 'KGAT_***', (r.stdout + r.stderr).strip())[-1500:]); return r.stdout + r.stderr
U = re.search(r'username:\s*(\S+)', subprocess.run([K, 'config', 'view'], capture_output=True, text=True, encoding='utf-8', env=ENV).stdout)[1]
G = os.environ.get('G', '')   # G=g -> data/real100g (grain along length), 2 min only
DS, KN = 'spade-real-bench' + (f'-{G}' if G else ''), f'spade-real-v2v3{G}-{ACC - 1}'
c = sys.argv[1]
if c == 'data':
    D = os.path.join(H, 'dataset'); shutil.rmtree(D, ignore_errors=True); os.makedirs(f'{D}/tests')
    ign = shutil.ignore_patterns('target', 'build.sh', '*.bak')
    shutil.copytree(f'{R}/solver', f'{D}/v2', ignore=ign); shutil.copytree(f'{R}/v3', f'{D}/v3', ignore=shutil.ignore_patterns('target', '*.bak', 'bundle*', 'cases', 'results', 'kernels', '__pycache__', '*.py', '*.csv', '*.json'))
    shutil.copy(f'{R}/v3/Cargo.lock', f'{D}/v3/') if os.path.exists(f'{R}/v3/Cargo.lock') else None
    shutil.copy(f'{R}/bench/validate.py', D);     LST = f'{R}/kaggle/mix20.txt' if G == 'mix' else f'{R}/kaggle/real20.txt'; shutil.copy(LST, f'{D}/real20.txt')
    for n in open(LST).read().split(): shutil.copy(f'{R}/data/' + ('mix100' if G == 'mix' else f'real100{G}') + f'/{n}', f'{D}/tests/')
    json.dump(dict(title=DS, id=f'{U}/{DS}', licenses=[dict(name='other')]), open(f'{D}/dataset-metadata.json', 'w'))
    kg('datasets', 'create', '-p', D, '--dir-mode', 'zip')
if c == 'run':
    D = os.path.join(H, 'out', KN); os.makedirs(D, exist_ok=True); s = open(f'{H}/bench_real.py', encoding='utf-8').read()
    open(f'{D}/bench_real.py', 'w', encoding='utf-8').write(s.replace('SHARD, SHARDS = 0, 2', f'SHARD, SHARDS = {ACC - 1}, 2').replace('BUDGETS, SEED = [112, 292]', 'BUDGETS, SEED = [112]' if G == 'g' else 'BUDGETS, SEED = [112, 292]'))
    json.dump(dict(id=f'{U}/{KN}', title=KN, code_file='bench_real.py', language='python', kernel_type='script', is_private=True, enable_gpu=False, enable_tpu=False, enable_internet=True, dataset_sources=[f'{U}/{DS}'], competition_sources=[], kernel_sources=[]), open(f'{D}/kernel-metadata.json', 'w'))
    kg('kernels', 'push', '-p', D)
if c == 'status': kg('kernels', 'status', f'{U}/{KN}')
if c == 'ds': kg('datasets', 'status', f'{U}/{DS}')
if c == 'pull': kg('kernels', 'output', f'{U}/{KN}', '-p', f'{H}/results/{KN}', '-o')
