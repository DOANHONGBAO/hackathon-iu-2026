#!/usr/bin/env bash
# SPaDe Distributed Cluster Manager (Linux + Windows workers over LAN / Tailscale + auto SSH-tunnel fallback)
# Reads local node inventory from `cluster.env` (copy from `cluster.env.example`).
set -euo pipefail

REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "${REPO_ROOT}"

ORCH_PORT="${ORCH_PORT:-8700}"
ORCH_URL="http://127.0.0.1:${ORCH_PORT}"
LINUX_BIN_DIR="${REPO_ROOT}/solver/target/release"
WIN_BIN_DIR="${REPO_ROOT}/solver/target/win-release"
LOG_DIR="${REPO_ROOT}/.cluster_logs"
CLUSTER_ENV_FILE="${CLUSTER_ENV:-${REPO_ROOT}/cluster.env}"
mkdir -p "${LOG_DIR}"

LOCAL_NODE_NAME="local-coordinator"
LOCAL_THREADS="${LOCAL_THREADS:-4}"
REMOTE_NODES=()

if [ -f "${CLUSTER_ENV_FILE}" ]; then
  # shellcheck disable=SC1090
  source "${CLUSTER_ENV_FILE}"
fi

SSH_OPTS=(-o BatchMode=yes -o ConnectTimeout=8 -o StrictHostKeyChecking=no)

check_idle_before_replace() {
  local name="$1"
  local ip="$2"
  local health
  health="$(curl -sS --max-time 2 "http://${ip}:8765/health" 2>/dev/null || true)"
  if [ -n "${health}" ]; then
    local active
    active="$(printf '%s' "${health}" | "${REPO_ROOT}/.venv/bin/python" -c 'import json,sys; d=json.load(sys.stdin); print(d.get("active_jobs",0))' 2>/dev/null || echo 0)"
    if [ "${active}" != "0" ]; then
      echo "[deploy] SKIP ${name}: currently running ${active} active job(s)! Keeping existing worker untouched." >&2
      return 1
    fi
  fi
  return 0
}

deploy_linux_node() {
  local ssh_target="$1"
  local ip="$2"
  local name="$3"
  local threads="$4"
  local nice_prefix="${5:-}"
  if ! check_idle_before_replace "${name}" "${ip}"; then
    return 0
  fi
  echo "[deploy:linux] ${name} (${ssh_target}, max_threads=${threads})..."
  ssh "${SSH_OPTS[@]}" "${ssh_target}" "mkdir -p ~/spade-worker && (pkill -x finals-worker || true) && sleep 0.25"
  scp -q "${SSH_OPTS[@]}" "${LINUX_BIN_DIR}/finals-nest" "${LINUX_BIN_DIR}/finals-worker" "${ssh_target}:~/spade-worker/"
  ssh "${SSH_OPTS[@]}" "${ssh_target}" \
    "chmod +x ~/spade-worker/finals-nest ~/spade-worker/finals-worker && setsid -f ${nice_prefix} ~/spade-worker/finals-worker --host 0.0.0.0 --port 8765 --max-threads ${threads} --name ${name} > ~/spade-worker/worker.log 2>&1 < /dev/null"
}

deploy_windows_node() {
  local ssh_target="$1"
  local ip="$2"
  local name="$3"
  local threads="$4"
  if [ ! -f "${WIN_BIN_DIR}/finals-nest.exe" ] || [ ! -f "${WIN_BIN_DIR}/finals-worker.exe" ]; then
    echo "[deploy:win] ERROR: Missing ${WIN_BIN_DIR}/finals-*.exe (cross-compile with cargo-zigbuild first!)" >&2
    return 1
  fi
  if ! check_idle_before_replace "${name}" "${ip}"; then
    return 0
  fi
  echo "[deploy:win] ${name} (${ssh_target}, max_threads=${threads})..."
  ssh "${SSH_OPTS[@]}" "${ssh_target}" \
    'mkdir spade-worker 2>nul & taskkill /F /IM finals-worker.exe 2>nul & exit /b 0' \
    >/dev/null 2>&1 || true
  sleep 0.5
  scp -q "${SSH_OPTS[@]}" "${WIN_BIN_DIR}/finals-nest.exe" "${WIN_BIN_DIR}/finals-worker.exe" "${ssh_target}:spade-worker/"
  # Spawn completely detached via WMI Win32_Process.Create (EncodedCommand avoids cmd.exe quoting issues)
  local b64_run
  b64_run="$("${REPO_ROOT}/.venv/bin/python" -c "import base64; s='\$cmd = \"\$env:USERPROFILE\\\\spade-worker\\\\finals-worker.exe --host 0.0.0.0 --port 8765 --max-threads ${threads} --name ${name}\"; Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments @{CommandLine=\$cmd} | Out-Null'; print(base64.b64encode(s.encode('utf-16le')).decode())")"
  ssh "${SSH_OPTS[@]}" "${ssh_target}" "powershell -NoProfile -EncodedCommand ${b64_run}" >/dev/null 2>&1 || true
}

ensure_node_reachability() {
  local name="$1"
  local ip="$2"
  local ssh_target="$3"
  local tunnel_port="$4"
  local prefer_tunnel="${5:-0}"
  if [ "${prefer_tunnel}" != "1" ] && curl -sS --max-time 3 "http://${ip}:8765/health" >/dev/null 2>&1; then
    echo "http://${ip}:8765"
    return 0
  fi
  # Firewall blocked inbound 8765 or flaky relay -> open lightweight persistent SSH port-forward
  pkill -f "127.0.0.1:${tunnel_port}:127.0.0.1:8765" 2>/dev/null || true
  sleep 0.1
  ssh -f -N "${SSH_OPTS[@]}" -o ExitOnForwardFailure=yes -o ServerAliveInterval=15 -o ServerAliveCountMax=3 \
    -L "127.0.0.1:${tunnel_port}:127.0.0.1:8765" "${ssh_target}" 2>/dev/null || true
  sleep 0.6
  if curl -sS --max-time 3 "http://127.0.0.1:${tunnel_port}/health" >/dev/null 2>&1; then
    echo "http://127.0.0.1:${tunnel_port}"
    return 0
  fi
  echo "http://${ip}:8765"
  return 1
}

start_local_worker() {
  if ! check_idle_before_replace "${LOCAL_NODE_NAME}" "127.0.0.1"; then
    return 0
  fi
  echo "[start:local] ${LOCAL_NODE_NAME} reserve worker (127.0.0.1:8765, max_threads=${LOCAL_THREADS})..."
  pkill -x finals-worker 2>/dev/null || true
  sleep 0.2
  setsid -f "${LINUX_BIN_DIR}/finals-worker" \
    --host 127.0.0.1 --port 8765 --max-threads "${LOCAL_THREADS}" --name "${LOCAL_NODE_NAME}" \
    > "${LOG_DIR}/local_worker.log" 2>&1 < /dev/null
}

start_orchestrator() {
  echo "[start:orchestrator] port=${ORCH_PORT}..."
  pkill -f "orchestrator.py --port ${ORCH_PORT}" 2>/dev/null || true
  sleep 0.3
  local cfg_path="${REPO_ROOT}/cluster_nodes.json"
  if [ ! -f "${cfg_path}" ] && [ -f "${REPO_ROOT}/cluster_nodes.example.json" ]; then
    cfg_path="${REPO_ROOT}/cluster_nodes.example.json"
  fi
  setsid -f "${REPO_ROOT}/.venv/bin/python" "${REPO_ROOT}/orchestrator.py" \
    --port "${ORCH_PORT}" --config "${cfg_path}" \
    > "${LOG_DIR}/orchestrator.log" 2>&1 < /dev/null
  for _ in $(seq 1 25); do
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
    with urllib.request.urlopen("${ORCH_URL}/status", timeout=5) as r:
        st = json.loads(r.read().decode())
except Exception as e:
    print(f"[cluster] Orchestrator offline at ${ORCH_URL}: {e}")
    raise SystemExit(1)

print(f"=== SPaDe Cluster Orchestrator (${ORCH_URL}) ===")
print(f"Nodes Online: {st['online_nodes']}/{st['total_nodes']} | Threads: {st['total_max_threads']} (remote primary: {st['primary_remote_threads']}) | Inflight: {st['total_inflight_threads']}T | Avg CPU: {st['avg_cpu_pct']}% | Dispatched: {st['total_dispatched']} (retries={st['total_retries']}, fallback={st['total_local_fallbacks']})")
print(f"{'NODE':12} {'STATUS':9} {'OS':8} {'PRIO':4} {'THREADS':11} {'CPU%':6} {'RAM_FREE':10} {'RTT':7} {'DONE/FAIL':10} {'URL'}")
print("-" * 106)
for n in st["nodes"]:
    th = f"{n['inflight_threads']}/{n['max_threads']} ({n['cpus']}c)"
    ram = f"{n['ram_free_mb']}MB" if n["ram_total_mb"] else "-"
    rtt = f"{n['latency_ms']:.1f}ms" if n["latency_ms"] > 0 else "-"
    df = f"{n['completed_jobs']}/{n['failed_jobs']}"
    print(f"{n['name']:12} {n['status']:9} {n['os']:8} {n['priority']:<4} {th:11} {n['cpu_pct']:5.1f}% {ram:10} {rtt:7} {df:10} {n['url']}")
PYEOF
}

cmd="${1:-status}"
case "${cmd}" in
  deploy)
    if [ ! -f "${CLUSTER_ENV_FILE}" ]; then
      echo "[cluster] Note: ${CLUSTER_ENV_FILE} not found (copy from cluster.env.example to configure remote workers). Deploying local worker only."
    fi
    for spec in "${REMOTE_NODES[@]}"; do
      [ -z "${spec}" ] && continue
      IFS='|' read -r n_name n_os n_ssh n_ip n_th n_tp n_nice <<< "${spec}"
      if [ "${n_os}" = "windows" ]; then
        deploy_windows_node "${n_ssh}" "${n_ip}" "${n_name}" "${n_th}" &
      else
        deploy_linux_node "${n_ssh}" "${n_ip}" "${n_name}" "${n_th}" "${n_nice}" &
      fi
    done
    wait || true
    start_local_worker
    sleep 1.2

    resolved_lines=()
    for spec in "${REMOTE_NODES[@]}"; do
      [ -z "${spec}" ] && continue
      IFS='|' read -r n_name n_os n_ssh n_ip n_th n_tp n_nice <<< "${spec}"
      n_url="$(ensure_node_reachability "${n_name}" "${n_ip}" "${n_ssh}" "${n_tp}" 0 || true)"
      resolved_lines+=("    {\"name\": \"${n_name}\", \"url\": \"${n_url}\", \"priority\": 0, \"enabled\": true},")
    done

    {
      echo "{"
      echo "  \"nodes\": ["
      for line in "${resolved_lines[@]}"; do
        echo "${line}"
      done
      echo "    {\"name\": \"${LOCAL_NODE_NAME}\", \"url\": \"http://127.0.0.1:8765\", \"priority\": 1, \"enabled\": true}"
      echo "  ]"
      echo "}"
    } > "${REPO_ROOT}/cluster_nodes.json"

    start_orchestrator
    sleep 1.5
    print_status
    ;;
  start)
    start_local_worker
    resolved_pairs=()
    for spec in "${REMOTE_NODES[@]}"; do
      [ -z "${spec}" ] && continue
      IFS='|' read -r n_name n_os n_ssh n_ip n_th n_tp n_nice <<< "${spec}"
      n_url="$(ensure_node_reachability "${n_name}" "${n_ip}" "${n_ssh}" "${n_tp}" 0 || true)"
      resolved_pairs+=("${n_name}|${n_url}")
    done
    start_orchestrator
    for pair in "${resolved_pairs[@]}"; do
      IFS='|' read -r n_name n_url <<< "${pair}"
      register_or_update "${n_name}" "${n_url}" 0
    done
    register_or_update "${LOCAL_NODE_NAME}" "http://127.0.0.1:8765" 1
    sleep 1.2
    print_status
    ;;
  stop)
    echo "[stop] Stopping Orchestrator, tunnels, and workers..."
    pkill -f "orchestrator.py --port ${ORCH_PORT}" 2>/dev/null || true
    pkill -x finals-worker 2>/dev/null || true
    for spec in "${REMOTE_NODES[@]}"; do
      [ -z "${spec}" ] && continue
      IFS='|' read -r n_name n_os n_ssh n_ip n_th n_tp n_nice <<< "${spec}"
      [ -n "${n_tp}" ] && pkill -f "127.0.0.1:${n_tp}:127.0.0.1:8765" 2>/dev/null || true
      if [ "${n_os}" = "windows" ]; then
        ssh "${SSH_OPTS[@]}" "${n_ssh}" 'taskkill /F /IM finals-worker.exe 2>nul & exit /b 0' 2>/dev/null &
      else
        ssh "${SSH_OPTS[@]}" "${n_ssh}" "pkill -x finals-worker || true" 2>/dev/null &
      fi
    done
    wait || true
    echo "[stop] Done."
    ;;
  status)
    print_status
    ;;
  watch)
    INTERVAL="${2:-1.0}"
    "${REPO_ROOT}/.venv/bin/python" - "${ORCH_URL}" "${INTERVAL}" <<'PYEOF'
import json, sys, time, urllib.request

url = sys.argv[1].rstrip("/")
interval = max(0.4, float(sys.argv[2]))

def bar(val, total, width=14):
    ratio = min(1.0, max(0.0, (val / total) if total > 0 else 0.0))
    fill = int(round(ratio * width))
    return "#" * fill + "-" * (width - fill)

try:
    prev_disp = None
    prev_t = None
    while True:
        now = time.time()
        try:
            with urllib.request.urlopen(f"{url}/status", timeout=3) as r:
                st = json.loads(r.read().decode())
            rate = 0.0
            if prev_disp is not None and prev_t is not None and (now - prev_t) > 0.1:
                rate = max(0.0, (st["total_dispatched"] - prev_disp) / (now - prev_t) * 60.0)
            prev_disp, prev_t = st["total_dispatched"], now

            lines = []
            ts = time.strftime("%H:%M:%S")
            lines.append(f"\033[1;36m=== SPaDe Cluster Live Observer ({url})  [{ts}]  (Ctrl+C to exit) ===\033[0m")
            lines.append(
                f"Online: \033[1;32m{st['online_nodes']}/{st['total_nodes']}\033[0m | "
                f"Active Threads: \033[1;33m{st['total_inflight_threads']}/{st['total_max_threads']}T\033[0m "
                f"[{bar(st['total_inflight_threads'], st['total_max_threads'], 20)}] | "
                f"Avg CPU: {st['avg_cpu_pct']:4.1f}% | "
                f"Jobs: {st['total_dispatched']} ({rate:.0f}/min, retry={st['total_retries']}, fb={st['total_local_fallbacks']})"
            )
            lines.append(f"{'NODE':11} {'ST':7} {'OS':7} {'P':1} {'THREADS':26} {'CPU%':17} {'RAM_FREE':10} {'RTT':7} {'DONE/F':8} {'AVG'}")
            lines.append("-" * 112)
            for n in st["nodes"]:
                st_c = "\033[32m" if n["status"] == "online" else ("\033[33m" if n["status"] == "degraded" else "\033[31m")
                th_b = bar(n["inflight_threads"], n["max_threads"], 10)
                th_s = f"[{th_b}] {n['inflight_threads']:2d}/{n['max_threads']:<2d} ({n['cpus']}c)"
                cp_b = bar(n["cpu_pct"], 100.0, 8)
                cp_s = f"[{cp_b}] {n['cpu_pct']:4.1f}%"
                ram = f"{n['ram_free_mb']}MB" if n["ram_total_mb"] else "-"
                rtt = f"{n['latency_ms']:.0f}ms" if n["latency_ms"] > 0 else "-"
                df = f"{n['completed_jobs']}/{n['failed_jobs']}"
                avg = f"{n['avg_solve_sec']:.1f}s" if n["avg_solve_sec"] else "-"
                lines.append(f"{n['name']:11} {st_c}{n['status']:7}\033[0m {n['os']:7} {n['priority']:<1} {th_s:26} {cp_s:17} {ram:10} {rtt:7} {df:8} {avg}")
            if st.get("recent_errors"):
                lines.append("\033[31mRecent errors:\033[0m " + " | ".join(st["recent_errors"][-2:]))
            lines.append(f"\033[90mMini Web Monitor: {url}/monitor  (zero overhead when closed)\033[0m")
            sys.stdout.write("\033[2J\033[H" + "\n".join(lines) + "\n")
            sys.stdout.flush()
        except Exception as e:
            sys.stdout.write(f"\033[2J\033[H[cluster watch] Orchestrator unreachable at {url}: {e}\n")
            sys.stdout.flush()
        time.sleep(interval)
except KeyboardInterrupt:
    print()
PYEOF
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
    echo "Usage: $0 {deploy|start|stop|status|watch|add-node <name> <url> [prio]|rm-node <name>}"
    exit 1
    ;;
esac
