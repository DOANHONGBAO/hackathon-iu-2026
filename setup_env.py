"""One-step setup (Windows, Linux, macOS): venv, packages, contest data, solver build, tests, Kaggle sign-in check.
usage: uv run --no-project setup_env.py            everything; safe to repeat
       uv run --no-project setup_env.py --build    only rebuild the solver and rerun the tests, e.g. after editing Rust code"""
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import urllib.request

ROOT = Path(__file__).resolve().parent
WIN = os.name == 'nt'
PY = ROOT / '.venv' / ('Scripts/python.exe' if WIN else 'bin/python')
PYTHON = '3.13'  # uv downloads it when the machine has none
DATA = ROOT / 'data/extracted/ITHackathon-main'
DATA_COMMIT = '74dc598ba24ae50e4b483cc6d452a932927db66c'
TOOLCHAIN = 'nightly-2026-12-16'  # same as kaggle/kernel/bench.py
TOOLS = ROOT / 'tools'  # private Rust for Windows machines without one; ignored by git
GNU = 'x86_64-pc-windows-gnu'  # brings its own linker, so Visual Studio is not needed


def run(*cmd, **kw):
    print('>', *cmd, flush=True)
    if subprocess.run([str(c) for c in cmd], cwd=ROOT, **kw).returncode:
        raise SystemExit(f'Failed: {" ".join(map(str, cmd))}')


def rust():
    """(rustup, cargo, toolchain, environment). An installed Rust wins; Windows falls back to a private copy in tools/."""
    env = {**os.environ, 'RUSTFLAGS': os.environ.get('RUSTFLAGS', '-C target-cpu=native')}
    ext = '.exe' if WIN else ''
    for folder in (None, Path.home() / '.cargo/bin'):
        rustup, cargo = (shutil.which(n, path=folder and str(folder)) for n in ('rustup', 'cargo'))
        if rustup and cargo:
            return rustup, cargo, TOOLCHAIN, env
    if not WIN:
        raise SystemExit('Rust is missing. Install it from https://rustup.rs, open a new terminal and run this script again.')
    env.update(RUSTUP_HOME=str(TOOLS / 'rustup'), CARGO_HOME=str(TOOLS / 'cargo'))
    env['RUSTFLAGS'] += ' -C link-self-contained=yes'  # mixing in another MinGW from PATH gives programs that crash
    rustup, cargo = (TOOLS / 'cargo/bin' / (n + ext) for n in ('rustup', 'cargo'))
    if not (rustup.is_file() and cargo.is_file()):
        url = f'https://static.rust-lang.org/rustup/dist/{GNU}/rustup-init.exe'
        print(f'Rust not found: installing a private copy in {TOOLS} (about 850 MB)', flush=True)
        exe, digest = urllib.request.urlopen(url).read(), urllib.request.urlopen(url + '.sha256').read().split()[0].decode()
        if hashlib.sha256(exe).hexdigest() != digest:
            raise SystemExit('rustup-init.exe does not match its checksum; try again.')
        TOOLS.mkdir(exist_ok=True)
        (TOOLS / 'rustup-init.exe').write_bytes(exe)
        run(TOOLS / 'rustup-init.exe', '-y', '-q', '--no-modify-path', '--profile', 'minimal', '--default-host', GNU, '--default-toolchain', 'none', env=env)
    return rustup, cargo, f'{TOOLCHAIN}-{GNU}', env


def packages():
    uv = shutil.which('uv')
    if not uv:
        raise SystemExit('uv is missing. Install it from https://docs.astral.sh/uv/ and run this script again.')
    if not PY.is_file():
        run(uv, 'venv', '--python', PYTHON, ROOT / '.venv')
    run(uv, 'pip', 'install', '-q', '--python', PY, '-r', ROOT / 'requirements.txt')


def data():
    if (DATA / 'train/set_000999.json').is_file():
        return print('Contest data present')
    run('git', 'clone', '-q', 'https://github.com/miqua2308/ITHackathon.git', DATA)
    run('git', '-C', DATA, 'checkout', '-q', '--detach', DATA_COMMIT)


def build():
    rustup, cargo, toolchain, env = rust()
    run(rustup, 'toolchain', 'install', toolchain, '--profile', 'minimal', '--no-self-update', env=env)
    run(cargo, f'+{toolchain}', 'build', '--release', '--locked', '--features', 'simd', '--manifest-path', ROOT / 'solver/Cargo.toml', env=env)


def main():
    if sys.version_info < (3, 11):
        raise SystemExit('Python 3.11 or newer is needed (current Kaggle CLI).')
    only_build = sys.argv[1:] == ['--build']
    if sys.argv[1:] and not only_build:
        raise SystemExit(__doc__)
    if not only_build:
        packages()
        data()
    build()
    run(PY, ROOT / 'bench/test_validate.py')
    if not only_build:
        print('\nKaggle:')
        subprocess.run([str(PY), str(ROOT / 'kaggle/push.py'), 'check'], cwd=ROOT)
    print(f'\nReady. Use this Python: {PY}')


if __name__ == '__main__':
    main()
