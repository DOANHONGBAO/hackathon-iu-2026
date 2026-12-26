"""ACC=1|2|3 python push_ideas.py data|ds|run|status|pull [round] : v4 idea screening, two kernels per account, PRIVATE uploads only.
Tokens are read at run time from the dhbaro project's file, never printed or copied."""
import json, os, re, shutil, subprocess, sys
H = os.path.dirname(os.path.abspath(__file__)); R = os.path.dirname(os.path.dirname(H)); K = os.path.join(R, 'tools/venv/Scripts/kaggle.exe'); ENV = dict(os.environ, PYTHONUTF8='1')
TXT = open('D:/NCKH/DEEPFAKE/experiments/ffpp_mesorch_baseline/apikaggle.txt', encoding='utf-8').read(); ACC = int(os.environ.get('ACC', 1))
assert ACC in (1, 2, 3)
ENV['KAGGLE_API_TOKEN'] = re.search(r'KGAT_\S+', TXT[TXT.index(f'acc{ACC}:'):TXT.index(f'acc{ACC + 1}:')])[0]
def kg(*a): r = subprocess.run([K, *a], capture_output=True, text=True, encoding='utf-8', env=ENV); print(re.sub(r'KGAT_\S+', 'KGAT_***', (r.stdout + r.stderr).strip())[-600:]); return r.stdout + r.stderr
U = re.search(r'username:\s*(\S+)', subprocess.run([K, 'config', 'view'], capture_output=True, text=True, encoding='utf-8', env=ENV).stdout)[1]
c = sys.argv[1]; RND = sys.argv[2] if len(sys.argv) > 2 else '1'; DS = f'spade-ideas-r{os.environ.get("DSR", RND)}'; SH = (2 * ACC - 2, 2 * ACC - 1)
D = os.path.join(H, f'dataset_ideas_{ACC}')
if c == 'data':
    shutil.rmtree(D, ignore_errors=True); os.makedirs(f'{D}/tests')
    shutil.copytree(f'{R}/v4', f'{D}/v4', ignore=shutil.ignore_patterns('target', 'build.sh', '*.bak')); shutil.copy(f'{R}/bench/validate.py', D)
    old = [f'set_{i}.json' for i in open(f'{R}/bench/files20.txt').read().split() if not os.environ.get('NOOLD')]; mix = open(f'{R}/kaggle/{os.environ.get("MIX", "mix20")}.txt').read().split()
    for n in old: shutil.copy(f'{R}/data/extracted/ITHackathon-main/train/{n}', f'{D}/tests/')
    for n in mix: shutil.copy(f'{R}/data/{"freesewing20" if n.startswith("fs_") else "btcmix100" if n.startswith("btc") else "extracted/ITHackathon-main/train" if n.startswith("set") else "mix100"}/{n}', f'{D}/tests/')
    open(f'{D}/tests.txt', 'w').write('\n'.join(old + mix))
    json.dump(dict(title=DS, id=f'{U}/{DS}', licenses=[dict(name='other')]), open(f'{D}/dataset-metadata.json', 'w'))
    kg('datasets', 'create', '-p', D, '--dir-mode', 'zip', '-q')
if c == 'ds': kg('datasets', 'status', f'{U}/{DS}')
for s in SH:
    KN = f'spade-ideas-r{RND}-{s}'
    if c == 'run':
        O = os.path.join(H, 'out', KN); os.makedirs(O, exist_ok=True); t = open(f'{H}/{os.environ.get("SRC", "bench_ideas.py")}', encoding='utf-8').read()
        open(f'{O}/bench_ideas.py', 'w', encoding='utf-8').write(t.replace('SHARD, SHARDS, SEEDS = 0, 6, [1]', f'SHARD, SHARDS, SEEDS = {s}, 6, {os.environ.get("SEEDS", "[1]")}'))
        json.dump(dict(id=f'{U}/{KN}', title=KN, code_file='bench_ideas.py', language='python', kernel_type='script', is_private=True, enable_gpu=False, enable_tpu=False, enable_internet=True, dataset_sources=[f'{U}/{DS}'], competition_sources=[], kernel_sources=[]), open(f'{O}/kernel-metadata.json', 'w'))
        kg('kernels', 'push', '-p', O)
    if c == 'status': kg('kernels', 'status', f'{U}/{KN}')
    if c == 'pull': kg('kernels', 'output', f'{U}/{KN}', '-p', f'{H}/results/{KN}', '-o')
    if c == 'logs':
        r = subprocess.run([K, 'kernels', 'logs', f'{U}/{KN}'], capture_output=True, text=True, encoding='utf-8', env=ENV); print(s, '\n'.join(l for l in (r.stdout + r.stderr).splitlines() if ' min' in l or 'rror' in l)[-1500:])
