#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
export RUSTFLAGS="${RUSTFLAGS:--C target-cpu=native}"
cargo +nightly build --release --locked --features simd "$@"
