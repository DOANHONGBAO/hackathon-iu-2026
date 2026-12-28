#!/usr/bin/env bash
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${REPO_ROOT}"

HOST="${HOST:-0.0.0.0}"
PORT="${PORT:-8000}"

# Detect Python environment
if [ -x "${REPO_ROOT}/.venv/bin/uvicorn" ]; then
  VENV_BIN="${REPO_ROOT}/.venv/bin"
elif [ -x "${REPO_ROOT}/web_demo/backend/.venv/bin/uvicorn" ]; then
  VENV_BIN="${REPO_ROOT}/web_demo/backend/.venv/bin"
else
  echo "[start_server] Tạo Python venv tại .venv..."
  python3 -m venv "${REPO_ROOT}/.venv"
  "${REPO_ROOT}/.venv/bin/pip" install -r "${REPO_ROOT}/backend/requirements.txt"
  VENV_BIN="${REPO_ROOT}/.venv/bin"
fi

# Ensure Rust finals-nest binary exists (NFP180 + Fast LBF + LP2)
if [ ! -x "${REPO_ROOT}/solver/target/release/finals-nest" ]; then
  echo "[start_server] Đang build Rust finals-nest binary (--release --features simd)..."
  NIGHTLY_TC="$(rustup toolchain list | awk '/nightly/{print $1; exit}')"
  NIGHTLY_TC="${NIGHTLY_TC:-nightly}"
  (cd "${REPO_ROOT}/solver" && RUSTFLAGS="-C target-cpu=native" cargo +"${NIGHTLY_TC}" build --release --features simd --bin finals-nest)
fi

# Ensure Frontend production build exists
if [ ! -f "${REPO_ROOT}/frontend/dist/index.html" ]; then
  echo "[start_server] Đang build giao diện frontend..."
  (cd "${REPO_ROOT}/frontend" && ([ -d node_modules ] || npm install) && npm run build)
fi

echo "=================================================================="
echo " SPaDe Cutting Plan Studio — IT Hackathon 2026 Final Round"
echo " Local URL : http://127.0.0.1:${PORT}"
echo " Public URL: cloudflared tunnel --url http://localhost:${PORT}"
echo " Nhấn Ctrl+C để dừng máy chủ."
echo "=================================================================="

exec "${VENV_BIN}/uvicorn" backend.main:app --host "${HOST}" --port "${PORT}" --workers 1
