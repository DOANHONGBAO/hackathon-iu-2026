#!/usr/bin/env bash
# Cai dat mot lan tren Fedora
set -e; cd "$(dirname "$0")"
sudo dnf install -y gcc gcc-c++ python3 python3-pip curl
command -v rustup >/dev/null || [ -x "$HOME/.cargo/bin/rustup" ] || curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs | sh -s -- -y --profile minimal
export PATH="$HOME/.cargo/bin:$PATH"
rustup toolchain install nightly-2026-12-16 --profile minimal
python3 -m venv venv && venv/bin/pip install -q numpy shapely
RUSTFLAGS="-C target-cpu=native" cargo +nightly-2026-12-16 build --release --locked --features simd --manifest-path solver/Cargo.toml
echo "Xong. Chay thu: venv/bin/python chay.py thu"
