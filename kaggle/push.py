"""Run solver variants on Kaggle with the Kaggle API, as private kernels of the signed-in account.

  check    show the signed-in account; changes nothing
  bundle   build kaggle/dataset locally; uploads nothing
  data     upload solver + checker + 1000 inputs as a private dataset. Repeat after every change to the solver
  smoke    2 files, 20 s per run: proves that build and checker work
  run      the real experiment, one kernel per shard (all shards unless --shard is given).
           Shards run at the same time; when Kaggle has no free session, the rest wait here for one
  status   state of the kernels
  pull     download results to kaggle/out/downloads

smoke, run, status and pull take the same --name, --shards and --shard."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
TRAIN = ROOT / 'data/extracted/ITHackathon-main/train'
DEST = HERE / 'dataset'
VARIANTS = json.loads((ROOT / 'bench/variants.json').read_text(encoding='utf-8'))
HOURS = 11.2  # keep in step with kernel/bench.py
AUTH = """Not signed in to Kaggle. Easiest: run 'kaggle auth login' in the .venv and sign in with the browser.
Or create a token on https://www.kaggle.com/settings/api, then either
  save the KGAT_... text as access_token (no extension) in the .kaggle folder of your home directory, or
  save the legacy kaggle.json there.
Never put a token in this repository or in a chat."""


def cli():
    exe = 'kaggle.exe' if os.name == 'nt' else 'kaggle'
    here = Path(sys.executable).parent / exe  # the venv's own copy, also when it is not activated
    found = str(here) if here.is_file() else shutil.which('kaggle')
    if not found:
        raise SystemExit('Kaggle CLI missing. Run: uv run --no-project setup_env.py')
    return found


def kg(*args, quiet=False, check=True):
    """Run the CLI, echo its output, stop on failure. Some failures only show in the text, not in the exit code."""
    env = {**os.environ, 'PYTHONUTF8': '1'}
    reads = args[1] in ('status', 'view', 'output')
    for left in range(5 if reads else 0, -1, -1):
        r = subprocess.run([cli(), *map(str, args)], capture_output=True, text=True, encoding='utf-8', errors='replace', env=env)
        text = (r.stdout + r.stderr).strip()
        # Only commands that change nothing: one CLI call opens several connections, so an upload or push
        # that lost its connection may already have taken effect
        if not left or not re.search(r'ConnectTimeoutError|NewConnectionError|NameResolutionError', text):
            break
        print(f'No connection to Kaggle, {left} tries left', flush=True)
        time.sleep(5)
    if not quiet and text:
        print(text, flush=True)
    if check and (r.returncode or re.search(r'push error|creation error|could not be added', re.sub(r'\s+', ' ', text), re.I)):
        raise SystemExit(f"kaggle {' '.join(map(str, args[:2]))} failed" + (f':\n{text}' if quiet else ''))
    return r.returncode, text


def push(folder, kernel, retry):
    """Push one kernel; while the account has no free session, try again every `retry` seconds."""
    signin = 3
    while True:
        code, text = kg('kernels', 'push', '-p', folder, quiet=True, check=False)
        flat = re.sub(r'\s+', ' ', text)
        # the hourly renewal of the sign-in by another CLI call can hide it for a moment; nothing was sent then
        if signin and 'Authentication required' in flat:
            signin -= 1
            time.sleep(20)
            continue
        if not re.search(r'(maximum|max|limit).{0,40}session|session.{0,40}(limit|maximum|reached)', flat, re.I):
            print(text, flush=True)
            if code or re.search(r'push error|could not be added', flat, re.I):
                raise SystemExit(f'{kernel} failed')
            return
        print(f'{time.strftime("%H:%M")} no free Kaggle session for {kernel}, next try in {retry / 60:.0f} min', flush=True)
        time.sleep(retry)


def running(kernel):
    code, text = kg('kernels', 'status', kernel, quiet=True, check=False)
    return code == 0 and bool(re.search(r'has status "\S*(RUNNING|QUEUED)"', text, re.I))


def username():
    _, text = kg('config', 'view', quiet=True, check=False)
    m = re.search(r'username: (\S+)', text)
    if not m or m[1] == 'None':
        raise SystemExit(AUTH)
    return m[1]


def write(path, text):
    path.write_text(text, encoding='utf-8', newline='\n')


def sources():
    """(path in the bundle, file) for everything that defines the solver and the checker"""
    files = [(f'solver/{n}', ROOT / 'solver' / n) for n in ('Cargo.toml', 'Cargo.lock')] + [('validate.py', ROOT / 'bench/validate.py')]
    for top in ('src', 'vendor'):
        for f in sorted((ROOT / 'solver' / top).rglob('*')):
            rel = f.relative_to(ROOT / 'solver')
            if f.is_file() and not {'.git', 'target', '.env'} & set(rel.parts) and f.suffix != '.exe':
                files.append((f'solver/{rel.as_posix()}', f))
    return files


def code_id():
    h = hashlib.sha256()
    for name, f in sources():
        h.update(name.encode() + b'\0' + f.read_bytes().replace(b'\r\n', b'\n') + b'\0')
    return h.hexdigest()[:12]


def bundle():
    if not all((TRAIN / f'set_{i:06d}.json').is_file() for i in range(1000)):
        raise SystemExit('Missing train files. Run: uv run --no-project setup_env.py')
    if DEST.exists():
        shutil.rmtree(DEST)  # generated folder, ignored by git
    for name, f in sources():
        (DEST / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(f, DEST / name)
    (DEST / 'train').mkdir()
    for i in range(1000):
        shutil.copyfile(TRAIN / f'set_{i:06d}.json', DEST / 'train' / f'set_{i:06d}.json')
    write(DEST / 'BUNDLE.txt', code_id() + '\n')
    print(f'{DEST} code {code_id()}')


def upload(dataset):
    bundle()
    write(DEST / 'dataset-metadata.json', json.dumps(dict(title='perinest-bench', id=dataset, licenses=[dict(name='other')]), indent=2))
    code, text = kg('datasets', 'status', dataset, quiet=True, check=False)
    if code == 0:
        kg('datasets', 'version', '-p', DEST, '-m', f'code {code_id()}', '--dir-mode', 'zip')
    elif re.search(r'40[34]|not found|forbidden', text, re.I):  # Kaggle answers 403 for a dataset that does not exist
        kg('datasets', 'create', '-p', DEST, '--dir-mode', 'zip')
    else:
        raise SystemExit(f'Cannot tell whether {dataset} exists:\n{text}')
    print('Waiting for Kaggle to process the dataset ...', flush=True)
    for _ in range(60):
        time.sleep(10)
        code, text = kg('datasets', 'status', dataset, quiet=True, check=False)
        if code == 0 and text.splitlines()[-1].strip() == 'ready':
            print('ready')
            return
    print(f'Still processing. Check later with: kaggle datasets status {dataset}')


def config(a, shard):
    """Everything one kernel needs. The order is shuffled, so a run cut short is still a fair sample."""
    ids = [int(x) for x in a.ids.read_text().split()] if a.ids else list(range(1000))
    random.Random(7).shuffle(ids)
    smoke = a.action == 'smoke'
    return dict(bundle=code_id(), shard=shard, ids=ids[:2] if smoke else ids[shard::a.shards], seconds=20 if smoke else a.seconds,
                rot=a.rot, seeds=a.seed, variants={v: VARIANTS[v] for v in a.variants},
                features='simd,prof' if a.prof else 'simd', **(dict(lab=112, lab_method={'ends': 'cost'}.get(a.lab, a.lab), block_args=VARIANTS['spade-180']['args']) if a.lab else {}))


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('action', choices=['check', 'bundle', 'data', 'smoke', 'run', 'status', 'pull'])
    p.add_argument('--user', help='Kaggle username, default: the signed-in account')
    p.add_argument('--name', help='Experiment name in the kernel title, default rot-<ROT>')
    p.add_argument('--variants', nargs='+', choices=VARIANTS, default=['spade'])
    p.add_argument('--rot', default='file', help="Allowed rotation step in degrees, 'free', or 'file' for the input's own. A variant's own rot wins.")
    p.add_argument('--ids', type=Path, help='File with train IDs, default all 1000')
    p.add_argument('--seed', type=int, nargs='+', default=[1])
    p.add_argument('--seconds', type=float, default=112)
    p.add_argument('--long', action='store_true', help='Allow more --seconds than the contest does, to see what a faster solver could gain')
    p.add_argument('--prof', action='store_true', help='Build with cycle counters and keep the profile in "stderr" (slower, not for comparing results)')
    p.add_argument('--lab', nargs='?', const='ends', choices=['ends', 'blocks', 'fresh'], help='Only one stage, on the same saved blocks for every variant (its env), for --seconds: '
                   'the fabric ends (default) or the block search after stage 1. fresh: the whole block search, without saved blocks. Needs --rot 180')
    p.add_argument('--shards', type=int, default=6)
    p.add_argument('--shard', type=int, help='Only this shard, counted from 0')
    p.add_argument('--retry', type=float, default=300, help='Seconds between tries while all Kaggle sessions are busy')
    p.add_argument('--dry-run', action='store_true', help='Write the kernel folders without pushing them')
    a = p.parse_args()
    if a.action == 'bundle':
        return bundle()
    a.name = a.name or f'rot-{a.rot}'
    if not re.fullmatch(r'[a-z0-9]+(-[a-z0-9]+)*', a.name):
        p.error('--name takes lowercase letters, digits and single dashes.')
    if a.rot not in ('free', 'file') and not (a.rot.isdigit() and int(a.rot) > 0 and 360 % int(a.rot) == 0):
        p.error("--rot must be 'file', 'free' or divide 360.")
    if a.lab and a.rot != '180':
        p.error('--lab needs --rot 180.')
    if a.lab != 'fresh' and a.action in ('smoke', 'run') and any('part' in VARIANTS[v] for v in a.variants):
        p.error('Variants with a part of the types need --lab fresh.')
    if a.shards < 1 or (a.shard is not None and not 0 <= a.shard < a.shards):
        p.error('Need 0 <= shard < shards.')
    if not 0 < a.seconds <= (3600 if a.long else 118) or a.retry <= 0:
        p.error('--seconds must stay below the 120 s contest limit (3600 s with --long), and --retry above 0.')
    user = a.user or ('dry-run' if a.dry_run else username())
    if not re.fullmatch(r'[A-Za-z0-9_-]+', user):
        p.error('Bad --user.')
    dataset = f'{user}/perinest-bench'
    if a.action == 'check':
        print(f'Signed in as {user}. Local code {code_id()}. Dataset {dataset}: ', end='', flush=True)
        code, text = kg('datasets', 'status', dataset, quiet=True, check=False)
        return print(text if code == 0 else "not uploaded yet, run 'push.py data'")
    if a.action == 'data':
        return upload(dataset)
    smoke = a.action == 'smoke'
    shards = [0] if smoke else [a.shard] if a.shard is not None else range(a.shards)
    if a.action in ('smoke', 'run'):
        have = (DEST / 'BUNDLE.txt').read_text().strip() if (DEST / 'BUNDLE.txt').is_file() else None
        if have != code_id() and not a.dry_run:
            raise SystemExit("The solver changed since the last upload. Run 'python kaggle/push.py data' first.")
    pending = list(shards)
    for shard in shards:
        # status and pull with --name NAME-smoke address the smoke kernel
        name = f'perinest-{a.name}-smoke' if smoke else f'perinest-{a.name}' if a.name.endswith('-smoke') else f'perinest-{a.name}-{shard}'
        kernel = f'{user}/{name}'
        if a.action == 'status':
            kg('kernels', 'status', kernel, check=False)
        elif a.action == 'pull':
            kg('kernels', 'output', kernel, '-p', HERE / 'out/downloads' / name, '--force', check=False)
        else:
            cfg = config(a, shard)
            if not cfg['ids']:
                p.error(f'Shard {shard} is empty; use fewer --shards.')
            hours = len(cfg['ids']) * len(cfg['seeds']) * (sum(min(cfg['seconds'], v.get('seconds', cfg['seconds'])) + 1 for v in cfg['variants'].values()) + 36 * (a.lab in ('ends', 'blocks'))) / 3600
            print(f"{name}: {len(cfg['ids'])} files x {len(cfg['variants'])} variants x {len(cfg['seeds'])} seeds, about {hours:.1f} h"
                  + (f', only the first {HOURS} h will finish: use more --shards' if hours > HOURS else ''))
            dest = HERE / 'out' / name
            dest.mkdir(parents=True, exist_ok=True)
            script = (HERE / 'kernel/bench.py').read_text(encoding='utf-8')
            assert script.count('\nCFG = {}\n') == 1
            write(dest / 'bench.py', script.replace('\nCFG = {}\n', f'\nCFG = {cfg!r}\n'))
            write(dest / 'kernel-metadata.json', json.dumps(dict(id=kernel, title=name,
                  code_file='bench.py', language='python', kernel_type='script',
                  is_private=True, enable_gpu=False, enable_tpu=False, enable_internet=True,
                  dataset_sources=[dataset], competition_sources=[], kernel_sources=[]), indent=2))
            if not a.dry_run:
                if running(kernel):
                    print(f'{name} is already running, skipped. Use another --name for a new experiment.')
                else:
                    try:
                        push(dest, kernel, a.retry)
                    except (KeyboardInterrupt, SystemExit) as e:
                        raise SystemExit(f"{e or 'Stopped'}\nNot started: shards {pending}. Start each with the same command plus --shard N.")
                pending.remove(shard)
        if a.name.endswith('-smoke'):
            break


if __name__ == '__main__':
    sys.stdout.reconfigure(errors='replace')  # the CLI's progress bars do not fit every Windows code page
    main()
