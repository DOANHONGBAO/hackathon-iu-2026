#!/bin/bash
export CARGO_BUILD_JOBS=${CARGO_BUILD_JOBS:-2}
# Builds with the project-local toolchain in ../../../tools
cd "$(dirname "$0")"
export RUSTUP_HOME='D:\NCKH\HACKATHON-IU-2026\tools\rustup' CARGO_HOME='D:\NCKH\HACKATHON-IU-2026\tools\cargo'
export RUSTFLAGS='-C target-cpu=native' RUSTUP_TOOLCHAIN=nightly-x86_64-pc-windows-gnu
../../../tools/cargo/bin/cargo build --release --features simd "$@" 2>&1 | grep -E '^(error|warning: unused)|-->|Finished|= note|expected|found' | head -${LINES_MAX:-40}
