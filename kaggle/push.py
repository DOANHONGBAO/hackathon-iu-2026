"""Prepare data or submit a private benchmark using the current Kaggle CLI profile."""
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TRAIN = ROOT / 'data/extracted/ITHackathon-main/train'


def kg(*args):
    subprocess.run(['kaggle', *map(str, args)], check=True)


def write_json(path, data):
    path.write_text(json.dumps(data, indent=2), encoding='utf-8')


def bundle():
    dest = HERE / 'dataset'
    if not all((TRAIN / f'set_{i:06d}.json').is_file() for i in range(1000)):
        raise SystemExit('Missing train files. Follow the dataset steps in README.md.')
    dest.mkdir(exist_ok=False)
    for name in ('src', 'vendor'):
        shutil.copytree(ROOT / 'solver' / name, dest / 'solver' / name,
                        ignore=shutil.ignore_patterns('.git', 'target', '.env', '*.exe'))
    for name in ('Cargo.toml', 'Cargo.lock'):
        shutil.copy2(ROOT / 'solver' / name, dest / 'solver')
    shutil.copy2(ROOT / 'bench/validate.py', dest)
    (dest / 'train').mkdir()
    for i in range(1000):
        shutil.copy2(TRAIN / f'set_{i:06d}.json', dest / 'train')
    print(dest)
    return dest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['bundle', 'data', 'smoke', 'run', 'status', 'pull'])
    p.add_argument('--user', help='Kaggle username for remote commands')
    p.add_argument('--shard', type=int, choices=range(6))
    a = p.parse_args()
    if a.action == 'bundle':
        bundle()
        return
    if not a.user or not re.fullmatch(r'[A-Za-z0-9_-]+', a.user):
        p.error('Supply --user with your Kaggle username.')
    dataset = f'{a.user}/perinest-bench'
    if a.action == 'data':
        dest = bundle()
        write_json(dest / 'dataset-metadata.json', dict(title='perinest-bench',
                   id=dataset, licenses=[dict(name='other')]))
        kg('datasets', 'create', '-p', dest, '--dir-mode', 'zip')
        return
    if a.action == 'run' and a.shard is None:
        p.error('Supply --shard 0..5 for run.')
    smoke = a.shard is None or a.action == 'smoke'
    name = 'perinest-smoke' if smoke else f'perinest-shard-{a.shard}'
    kernel = f'{a.user}/{name}'
    if a.action == 'status':
        kg('kernels', 'status', kernel)
    elif a.action == 'pull':
        kg('kernels', 'output', kernel, '-p', HERE / 'out' / 'downloads' / name)
    else:
        dest = HERE / 'out' / name
        dest.mkdir(parents=True, exist_ok=True)
        script = (HERE / 'kernel/bench.py').read_text(encoding='utf-8')
        script = re.sub(r'SHARD, SHARDS, LIMIT = [^#\n]*',
                        f'SHARD, SHARDS, LIMIT = {0 if smoke else a.shard}, 6, {2 if smoke else 0}  ', script)
        (dest / 'bench.py').write_text(script, encoding='utf-8')
        write_json(dest / 'kernel-metadata.json', dict(id=kernel, title=name,
                   code_file='bench.py', language='python', kernel_type='script',
                   is_private=True, enable_gpu=False, enable_tpu=False, enable_internet=True,
                   dataset_sources=[dataset], competition_sources=[], kernel_sources=[]))
        kg('kernels', 'push', '-p', dest)


if __name__ == '__main__':
    main()
