#!/usr/bin/env bash
# SPaDe Distributed Cluster Manager (Phase 1: worker-local + worker-7 + worker-5 + DESKTOP-K07FB8C)
# Extensible: add msi, static, worker-1 anytime via `./cluster.sh add-node <name> <url> [priority]`
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${REPO_ROOT}"

ORCH_PORT="${ORCH_PORT:-8700}"
ORCH_URL="http://127.0.0.1:${ORCH_PORT}"
LINUX_BIN_DIR="${REPO_ROOT}/solver/target/release"
WIN_BIN_DIR="${REPO_ROOT}/solver/target/win-release"
LOG_DIR="${REPO_ROOT}/.cluster_logs"
mkdir -p "${LOG_DIR}"

# Phase 1 node specs ("chừa ra 2 luồng" per machine so owners stay smooth)
WORKER7_SSH="user@worker-7"
WORKER7_IP="100.64.0.17"
WORKER7_THREADS="${WORKER7_THREADS:-14}"

WORKER5_SSH="user@worker-5"
WORKER5_IP="100.64.0.15"
WORKER5_THREADS="${WORKER5_THREADS:-6}"
WORKER5_ENABLED="${WORKER5_ENABLED:-0}"
WORKER5_TUNNEL_PORT="18766"

DESKTOP_SSH="user-t@DESKTOP-K07FB8C"
DESKTOP_IP="100.64.0.12"
DESKTOP_THREADS="${DESKTOP_THREADS:-6}"
DESKTOP_TUNNEL_PORT="18767"

LOCAL_THREADS="${LOCAL_THREADS:-2}"

deploy_linux_node() {
  local ssh_target="$1"
  local name="$2"
  local threads="$3"
  echo "[deploy:linux] ${name} (${ssh_target}, max_threads=${threads})..."
  ssh -o ConnectTimeout=5 -o BatchMode=yes "${ssh_target}" "mkdir -p ~/spade-worker && (pkill -x finals-worker || true) && sleep 0.2"
  scp -q "${LINUX_BIN_DIR}/finals-nest" "${LINUX_BIN_DIR}/finals-worker" "${ssh_target}:~/spade-worker/"
  ssh -o ConnectTimeout=5 -o BatchMode=yes "${ssh_target}" \
    "chmod +x ~/spade-worker/finals-nest ~/spade-worker/finals-worker && setsid -f ~/spade-worker/finals-worker --host 0.0.0.0 --port 8765 --max-threads ${threads} --name ${name} > ~/spade-worker/worker.log 2>&1 < /dev/null"
}

deploy_windows_node() {
  local ssh_target="$1"
  local name="$2"
  local threads="$3"
  if [ ! -f "${WIN_BIN_DIR}/finals-nest.exe" ] || [ ! -f "${WIN_BIN_DIR}/finals-worker.exe" ]; then
    echo "[deploy:win] ERROR: Missing ${WIN_BIN_DIR}/finals-*.exe (build on DESKTOP-K07FB8C first!)" >&2
    return 1
  fi
  echo "[deploy:win] ${name} (${ssh_target}, max_threads=${threads})..."
  ssh -o ConnectTimeout=5 -o BatchMode=yes "${ssh_target}" \
    'powershell -NoProfile -Command "New-Item -ItemType Directory -Force -Path $env:USERPROFILE\spade-worker | Out-Null; Stop-Process -Name finals-worker,finals-nest -Force -ErrorAction SilentlyContinue"' \
    >/dev/null 2>&1 || true
  sleep 0.5
  scp -q "${WIN_BIN_DIR}/finals-nest.exe" "${WIN_BIN_DIR}/finals-worker.exe" "${ssh_target}:spade-worker/"
  # Spawn completely detached via WMI Win32_Process.Create so OpenSSH disconnect never kills worker!
  ssh -o ConnectTimeout=5 -o BatchMode=yes "${ssh_target}" \
    "powershell -NoProfile -Command \"\$cmd = \\\"\$env:USERPROFILE\\spade-worker\\finals-worker.exe --host 0.0.0.0 --port 8765 --max-threads ${threads} --name ${name}\\\"; Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=\$cmd} | Out-Null\""
}

ensure_windows_reachability() {
  local name="$1"
  local ip="$2"
  local ssh_target="$3"
  local tunnel_port="$4"
  if curl -sS --max-time 2 "http://${ip}:8765/health" >/dev/null 2>&1; then
    echo "http://${ip}:8765"
    return 0
  fi
  # Windows Firewall blocked inbound 8765 -> open lightweight persistent SSH port-forward!
  pkill -f "127.0.0.1:${tunnel_port}:127.0.0.1:8765" 2>/dev/null || true
  ssh -f -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3 \
    -L "127.0.0.1:${tunnel_port}:127.0.0.1:8765" "${ssh_target}" 2>/dev/null || true
  sleep 0.6
  if curl -sS --max-time 2 "http://127.0.0.1:${tunnel_port}/health" >/dev/null 2>&1; then
    echo "http://127.0.0.1:${tunnel_port}"
    return 0
  fi
  echo "http://${ip}:8765"
  return 1
}

start_local_worker() {
  echo "[start:local] worker-local reserve worker (port=8765, max_threads=${LOCAL_THREADS})..."
  pkill -x finals-worker 2>/dev/null || true
  sleep 0.2
  setsid -f "${LINUX_BIN_DIR}/finals-worker" \
    --host 127.0.0.1 --port 8765 --max-threads "${LOCAL_THREADS}" --name worker-local \
    > "${LOG_DIR}/local_worker.log" 2>&1 < /dev/null
}

start_orchestrator() {
  echo "[start:orchestrator] port=${ORCH_PORT}..."
  pkill -f "orchestrator.py --port ${ORCH_PORT}" 2>/dev/null || true
  sleep 0.3
  setsid -f "${REPO_ROOT}/.venv/bin/python" "${REPO_ROOT}/orchestrator.py" \
    --port "${ORCH_PORT}" --config "${REPO_ROOT}/cluster_nodes.json" \
    > "${LOG_DIR}/orchestrator.log" 2>&1 < /dev/null
  for _ in $(seq 1 20); do
    if curl -sS --max-time 1 "${ORCH_URL}/health" >/dev/null 2>&1; then
      break
    fi
    sleep 0.3
  done
}

register_or_update() {
  local name="$1"
  local url="$2"
  local prio="${3:-0}"
  curl -sS -X POST "${ORCH_URL}/nodes" \
    -H "Content-Type: application/json" \
    -d "{\"name\":\"${name}\",\"url\":\"${url}\",\"priority\":${prio}}" >/dev/null
}

print_status() {
  "${REPO_ROOT}/.venv/bin/python" - <<PYEOF
import json, urllib.request
try:
    with urllib.request.urlopen("${ORCH_URL}/status", timeout=3) as r:
        st = json.loads(r.read().decode())
except Exception as e:
    print(f"[cluster] Orchestrator offline at ${ORCH_URL}: {e}")
    raise SystemExit(1)

print(f"=== SPaDe Cluster Orchestrator (${ORCH_URL}) ===")
print(f"Nodes Online: {st['online_nodes']}/{st['total_nodes']} | Threads: {st['total_max_threads']} (remote primary: {st['primary_remote_threads']}) | Inflight: {st['total_inflight_threads']}T | Avg CPU: {st['avg_cpu_pct']}% | Dispatched: {st['total_dispatched']} (retries={st['total_retries']}, fallback={st['total_local_fallbacks']})")
print(f"{'NODE':12} {'STATUS':9} {'OS':8} {'PRIO':4} {'THREADS':10} {'CPU%':6} {'RAM_FREE':10} {'RTT':7} {'DONE/FAIL':10} {'URL'}")
print("-" * 105)
for n in st["nodes"]:
    th = f"{n['inflight_threads']}/{n['max_threads']} ({n['cpus']}c)"
    ram = f"{n['ram_free_mb']}MB" if n["ram_total_mb"] else "-"
    rtt = f"{n['latency_ms']:.1f}ms" if n["latency_ms"] > 0 else "-"
    df = f"{n['completed_jobs']}/{n['failed_jobs']}"
    print(f"{n['name']:12} {n['status']:9} {n['os']:8} {n['priority']:<4} {th:10} {n['cpu_pct']:5.1f}% {ram:10} {rtt:7} {df:10} {n['url']}")
PYEOF
}

cmd="${1:-status}"
case "${cmd}" in
  deploy)
    deploy_linux_node "${WORKER7_SSH}" "worker-7" "${WORKER7_THREADS}" || true
    if [ "${WORKER5_ENABLED}" = "1" ]; then
      deploy_windows_node "${WORKER5_SSH}" "worker-5" "${WORKER5_THREADS}" || true
    fi
    deploy_windows_node "${DESKTOP_SSH}" "desktop" "${DESKTOP_THREADS}" || true
    start_local_worker
    sleep 1.2
    S4_ENABLED_JSON="false"
    S4_URL="http://${WORKER5_IP}:8765"
    if [ "${WORKER5_ENABLED}" = "1" ]; then
      S4_ENABLED_JSON="true"
      S4_URL="$(ensure_windows_reachability worker-5 "${WORKER5_IP}" "${WORKER5_SSH}" "${WORKER5_TUNNEL_PORT}" || true)"
    fi
    DK_URL="$(ensure_windows_reachability desktop "${DESKTOP_IP}" "${DESKTOP_SSH}" "${DESKTOP_TUNNEL_PORT}" || true)"
    cat > "${REPO_ROOT}/cluster_nodes.json" <<JSONEOF
{
  "nodes": [
    {"name": "worker-7", "url": "http://${WORKER7_IP}:8765", "priority": 0, "enabled": true},
    {"name": "worker-5", "url": "${S4_URL}", "priority": 0, "enabled": ${S4_ENABLED_JSON}},
    {"name": "desktop", "url": "${DK_URL}", "priority": 0, "enabled": true},
    {"name": "worker-local", "url": "http://127.0.0.1:8765", "priority": 1, "enabled": true}
  ]
}
JSONEOF
    start_orchestrator
    sleep 1.0
    print_status
    ;;
  start)
    start_local_worker
    DK_URL="$(ensure_windows_reachability desktop "${DESKTOP_IP}" "${DESKTOP_SSH}" "${DESKTOP_TUNNEL_PORT}" || true)"
    start_orchestrator
    register_or_update "worker-7" "http://${WORKER7_IP}:8765" 0
    if [ "${WORKER5_ENABLED}" = "1" ]; then
      S4_URL="$(ensure_windows_reachability worker-5 "${WORKER5_IP}" "${WORKER5_SSH}" "${WORKER5_TUNNEL_PORT}" || true)"
      register_or_update "worker-5" "${S4_URL}" 0
    fi
    register_or_update "desktop" "${DK_URL}" 0
    register_or_update "worker-local" "http://127.0.0.1:8765" 1
    sleep 1.0
    print_status
    ;;
  stop)
    echo "[stop] Stopping Orchestrator, tunnels, and workers..."
    pkill -f "orchestrator.py --port ${ORCH_PORT}" 2>/dev/null || true
    pkill -x finals-worker 2>/dev/null || true
    pkill -f "127.0.0.1:${WORKER5_TUNNEL_PORT}:127.0.0.1:8765" 2>/dev/null || true
    pkill -f "127.0.0.1:${DESKTOP_TUNNEL_PORT}:127.0.0.1:8765" 2>/dev/null || true
    ssh -o ConnectTimeout=3 -o BatchMode=yes "${WORKER7_SSH}" "pkill -x finals-worker || true" 2>/dev/null || true
    ssh -o ConnectTimeout=3 -o BatchMode=yes "${WORKER5_SSH}" 'powershell -NoProfile -Command "Stop-Process -Name finals-worker,finals-nest -Force -ErrorAction SilentlyContinue"' 2>/dev/null || true
    ssh -o ConnectTimeout=3 -o BatchMode=yes "${DESKTOP_SSH}" 'powershell -NoProfile -Command "Stop-Process -Name finals-worker,finals-nest -Force -ErrorAction SilentlyContinue"' 2>/dev/null || true
    echo "[stop] Done."
    ;;
  status)
    print_status
    ;;
  add-node)
    NAME="${2:?Usage: ./cluster.sh add-node <name> <url> [priority]}"
    URL="${3:?Usage: ./cluster.sh add-node <name> <url> [priority]}"
    PRIO="${4:-0}"
    register_or_update "${NAME}" "${URL}" "${PRIO}"
    print_status
    ;;
  rm-node)
    NAME="${2:?Usage: ./cluster.sh rm-node <name>}"
    curl -sS -X DELETE "${ORCH_URL}/nodes/${NAME}" >/dev/null
    print_status
    ;;
  *)
    echo "Usage: $0 {deploy|start|stop|status|add-node <name> <url> [prio]|rm-node <name>}"
    exit 1
    ;;
esac
