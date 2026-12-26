//! Zero-dependency cross-platform (Linux + Windows) HTTP Worker Agent for SPaDe Cluster.
//!
//! Endpoints:
//!   GET  /health -> Live OS CPU%, free/total RAM, active_jobs, used_threads, max_threads
//!   POST /solve  -> Executes local `finals-nest` under strict thread-budget semaphore
//!
//! Usage:
//!   finals-worker --host 0.0.0.0 --port 8765 --max-threads 14 [--bin /path/to/finals-nest]

use flate2::read::GzDecoder;
use flate2::write::GzEncoder;
use flate2::Compression;
use serde::{Deserialize, Serialize};
use serde_json::Value;
use std::collections::{BTreeMap, HashMap};
use std::io::{BufRead, BufReader, Read, Write};
use std::net::{Shutdown, TcpListener, TcpStream};
use std::path::{Path, PathBuf};
use std::process::Command;
use std::sync::atomic::{AtomicU64, AtomicUsize, Ordering};
use std::sync::{Arc, Condvar, Mutex};
use std::time::{Duration, Instant, SystemTime, UNIX_EPOCH};

// ---------------------------------------------------------------------------
// Live OS CPU% & RAM Telemetry (Linux /proc + Windows kernel32, zero crates!)
// ---------------------------------------------------------------------------

#[derive(Clone, Copy, Default)]
struct SysStats {
    cpu_pct: f64,
    ram_free_mb: u64,
    ram_total_mb: u64,
}

#[cfg(target_os = "linux")]
fn read_linux_cpu_ticks() -> Option<(u64, u64)> {
    let txt = std::fs::read_to_string("/proc/stat").ok()?;
    let line = txt.lines().next()?;
    let nums: Vec<u64> = line
        .split_whitespace()
        .skip(1)
        .filter_map(|s| s.parse::<u64>().ok())
        .collect();
    if nums.len() < 4 {
        return None;
    }
    let idle = nums[3] + nums.get(4).copied().unwrap_or(0);
    let total: u64 = nums.iter().sum();
    Some((idle, total))
}

#[cfg(target_os = "linux")]
fn read_linux_ram_mb() -> (u64, u64) {
    let txt = match std::fs::read_to_string("/proc/meminfo") {
        Ok(t) => t,
        Err(_) => return (0, 0),
    };
    let mut avail_kb = 0u64;
    let mut free_kb = 0u64;
    let mut total_kb = 0u64;
    for line in txt.lines() {
        let mut parts = line.split_whitespace();
        let key = parts.next().unwrap_or("");
        let val = parts.next().and_then(|s| s.parse::<u64>().ok()).unwrap_or(0);
        match key {
            "MemAvailable:" => avail_kb = val,
            "MemFree:" => free_kb = val,
            "MemTotal:" => total_kb = val,
            _ => {}
        }
    }
    let free = if avail_kb > 0 { avail_kb } else { free_kb };
    (free / 1024, total_kb / 1024)
}

#[cfg(target_os = "windows")]
mod win_sys {
    #[repr(C)]
    #[derive(Clone, Copy, Default)]
    struct FileTime {
        low: u32,
        high: u32,
    }
    impl FileTime {
        fn as_u64(self) -> u64 {
            ((self.high as u64) << 32) | (self.low as u64)
        }
    }

    #[repr(C)]
    struct MemoryStatusEx {
        dw_length: u32,
        dw_memory_load: u32,
        ull_total_phys: u64,
        ull_avail_phys: u64,
        ull_total_page_file: u64,
        ull_avail_page_file: u64,
        ull_total_virtual: u64,
        ull_avail_virtual: u64,
        ull_avail_extended_virtual: u64,
    }

    #[repr(C)]
    struct ProcessPowerThrottlingState {
        version: u32,
        control_mask: u32,
        state_mask: u32,
    }

    pub const ABOVE_NORMAL_PRIORITY_CLASS: u32 = 0x0000_8000;
    pub const CREATE_NO_WINDOW: u32 = 0x0800_0000;

    #[link(name = "kernel32")]
    unsafe extern "system" {
        fn GetSystemTimes(idle: *mut FileTime, kernel: *mut FileTime, user: *mut FileTime) -> i32;
        fn GlobalMemoryStatusEx(buf: *mut MemoryStatusEx) -> i32;
        fn GetCurrentProcess() -> *mut std::ffi::c_void;
        fn SetPriorityClass(h_process: *mut std::ffi::c_void, dw_priority_class: u32) -> i32;
        fn SetProcessInformation(
            h_process: *mut std::ffi::c_void,
            process_information_class: u32,
            process_information: *const std::ffi::c_void,
            process_information_size: u32,
        ) -> i32;
    }

    /// Disable Windows 11 EcoQoS / background E-core throttling (critical for Session-0 WMI
    /// workers on Intel 12th/13th/14th Gen hybrid P+E CPUs like MSI i5-12450H!) and raise
    /// process priority to ABOVE_NORMAL so Thread Director unlocks all P-cores + Turbo Boost.
    pub fn disable_eco_qos_and_boost() {
        unsafe {
            let h = GetCurrentProcess();
            let _ = SetPriorityClass(h, ABOVE_NORMAL_PRIORITY_CLASS);
            // ProcessPowerThrottling = 4, Version = 1, EXECUTION_SPEED = 1, StateMask = 0 (disable throttling)
            let state = ProcessPowerThrottlingState {
                version: 1,
                control_mask: 1,
                state_mask: 0,
            };
            let _ = SetProcessInformation(
                h,
                4,
                (&state as *const ProcessPowerThrottlingState).cast(),
                std::mem::size_of::<ProcessPowerThrottlingState>() as u32,
            );
        }
    }

    pub fn read_cpu_ticks() -> Option<(u64, u64)> {
        let mut idle = FileTime::default();
        let mut kernel = FileTime::default();
        let mut user = FileTime::default();
        let ok = unsafe { GetSystemTimes(&mut idle, &mut kernel, &mut user) };
        if ok == 0 {
            return None;
        }
        // In Windows GetSystemTimes, `kernel` includes `idle`.
        let total = kernel.as_u64().saturating_add(user.as_u64());
        Some((idle.as_u64(), total))
    }

    pub fn read_ram_mb() -> (u64, u64) {
        let mut st = MemoryStatusEx {
            dw_length: std::mem::size_of::<MemoryStatusEx>() as u32,
            dw_memory_load: 0,
            ull_total_phys: 0,
            ull_avail_phys: 0,
            ull_total_page_file: 0,
            ull_avail_page_file: 0,
            ull_total_virtual: 0,
            ull_avail_virtual: 0,
            ull_avail_extended_virtual: 0,
        };
        let ok = unsafe { GlobalMemoryStatusEx(&mut st) };
        if ok == 0 {
            return (0, 0);
        }
        (st.ull_avail_phys / (1024 * 1024), st.ull_total_phys / (1024 * 1024))
    }
}

fn sample_cpu_ticks() -> Option<(u64, u64)> {
    #[cfg(target_os = "linux")]
    {
        return read_linux_cpu_ticks();
    }
    #[cfg(target_os = "windows")]
    {
        return win_sys::read_cpu_ticks();
    }
    #[cfg(not(any(target_os = "linux", target_os = "windows")))]
    {
        None
    }
}

fn sample_ram_mb() -> (u64, u64) {
    #[cfg(target_os = "linux")]
    {
        return read_linux_ram_mb();
    }
    #[cfg(target_os = "windows")]
    {
        return win_sys::read_ram_mb();
    }
    #[cfg(not(any(target_os = "linux", target_os = "windows")))]
    {
        (0, 0)
    }
}

fn get_hostname() -> String {
    if let Ok(h) = std::env::var("COMPUTERNAME") {
        if !h.trim().is_empty() {
            return h.trim().to_string();
        }
    }
    if let Ok(h) = std::env::var("HOSTNAME") {
        if !h.trim().is_empty() {
            return h.trim().to_string();
        }
    }
    #[cfg(target_os = "linux")]
    if let Ok(h) = std::fs::read_to_string("/etc/hostname") {
        if !h.trim().is_empty() {
            return h.trim().to_string();
        }
    }
    "unknown-worker".to_string()
}

// ---------------------------------------------------------------------------
// Thread-Budget Semaphore + RAII Guards
// ---------------------------------------------------------------------------

struct ThreadBudget {
    max_threads: usize,
    state: Mutex<(usize, usize)>, // (used_threads, active_jobs)
    cv: Condvar,
}

impl ThreadBudget {
    fn new(max_threads: usize) -> Self {
        Self {
            max_threads: max_threads.max(1),
            state: Mutex::new((0, 0)),
            cv: Condvar::new(),
        }
    }

    fn acquire(self: &Arc<Self>, want: usize, timeout: Duration) -> Result<BudgetGuard, String> {
        let need = want.clamp(1, self.max_threads);
        let deadline = Instant::now() + timeout;
        let mut guard = self.state.lock().map_err(|_| "budget lock poisoned".to_string())?;
        loop {
            if guard.0 == 0 || guard.0 + need <= self.max_threads {
                guard.0 += need;
                guard.1 += 1;
                return Ok(BudgetGuard {
                    budget: Arc::clone(self),
                    held: need,
                });
            }
            let now = Instant::now();
            if now >= deadline {
                return Err("worker thread budget saturated (timeout)".to_string());
            }
            let (g, _) = self
                .cv
                .wait_timeout(guard, deadline - now)
                .map_err(|_| "budget condvar poisoned".to_string())?;
            guard = g;
        }
    }

    fn snapshot(&self) -> (usize, usize) {
        self.state.lock().map(|g| *g).unwrap_or((0, 0))
    }
}

struct BudgetGuard {
    budget: Arc<ThreadBudget>,
    held: usize,
}

impl Drop for BudgetGuard {
    fn drop(&mut self) {
        if let Ok(mut g) = self.budget.state.lock() {
            g.0 = g.0.saturating_sub(self.held);
            g.1 = g.1.saturating_sub(1);
            self.budget.cv.notify_all();
        }
    }
}

struct TempDirGuard(PathBuf);

impl Drop for TempDirGuard {
    fn drop(&mut self) {
        let _ = std::fs::remove_dir_all(&self.0);
    }
}

// ---------------------------------------------------------------------------
// Worker State & Request/Response Payloads
// ---------------------------------------------------------------------------

struct WorkerState {
    host: String,
    os: &'static str,
    cpus: usize,
    max_threads: usize,
    bin_path: PathBuf,
    budget: Arc<ThreadBudget>,
    stats: Mutex<SysStats>,
    input_cache: Mutex<HashMap<String, PathBuf>>,
    input_cache_dir: PathBuf,
    completed_jobs: AtomicU64,
    failed_jobs: AtomicU64,
    req_seq: AtomicUsize,
    started_at: Instant,
}

#[derive(Serialize)]
struct HealthResponse {
    ok: bool,
    host: String,
    os: &'static str,
    cpus: usize,
    max_threads: usize,
    slots: usize,
    threads_per_slot: usize,
    used_threads: usize,
    active_jobs: usize,
    cpu_pct: f64,
    ram_free_mb: u64,
    ram_total_mb: u64,
    bin: bool,
    completed_jobs: u64,
    failed_jobs: u64,
    uptime_sec: u64,
}

#[derive(Deserialize)]
struct SolveRequest {
    #[serde(default)]
    input: Option<Value>,
    #[serde(default)]
    input_hash: Option<String>,
    ratio: BTreeMap<String, usize>,
    #[serde(default = "default_mode")]
    mode: String,
    #[serde(default = "default_time")]
    time_sec: f64,
    #[serde(default = "default_threads")]
    threads: usize,
    #[serde(default = "default_seed")]
    seed: u64,
    #[serde(default)]
    piece_angles: Option<Value>,
    #[serde(default)]
    locked: Option<Value>,
    #[serde(default)]
    stitch_blocks: Option<Vec<Value>>,
    #[serde(default)]
    stale_sec: Option<f64>,
    #[serde(default)]
    profile: Option<String>,
    #[serde(default)]
    symmetry: Option<String>,
    #[serde(default)]
    min_gap_mm: Option<f64>,
    #[serde(default)]
    warm_step: Option<f64>,
}

fn default_mode() -> String {
    "free_180".to_string()
}
fn default_time() -> f64 {
    5.0
}
fn default_threads() -> usize {
    1
}
fn default_seed() -> u64 {
    1
}

// ---------------------------------------------------------------------------
// Solve Execution via `finals-nest`
// ---------------------------------------------------------------------------

enum SolveError {
    CacheMiss(String),
    Failed(String),
}

fn sanitize_hash(h: &str) -> String {
    h.chars()
        .filter(|c| c.is_ascii_alphanumeric() || *c == '_' || *c == '-')
        .take(64)
        .collect()
}

fn resolve_input_path(
    state: &Arc<WorkerState>,
    req: &SolveRequest,
    td: &Path,
) -> Result<PathBuf, SolveError> {
    if let Some(raw_h) = &req.input_hash {
        let h = sanitize_hash(raw_h);
        if !h.is_empty() {
            if let Ok(cache) = state.input_cache.lock() {
                if let Some(p) = cache.get(&h) {
                    if p.is_file() {
                        return Ok(p.clone());
                    }
                }
            }
            if let Some(inp) = &req.input {
                let target = state.input_cache_dir.join(format!("inp_{h}.json"));
                let tmp = state.input_cache_dir.join(format!(
                    "inp_{h}_{}_{}.tmp",
                    std::process::id(),
                    state.req_seq.fetch_add(1, Ordering::Relaxed)
                ));
                let inp_str = serde_json::to_string(inp)
                    .map_err(|e| SolveError::Failed(format!("serialize input: {e}")))?;
                std::fs::write(&tmp, inp_str)
                    .map_err(|e| SolveError::Failed(format!("write cached input: {e}")))?;
                let _ = std::fs::rename(&tmp, &target).or_else(|_| {
                    let r = std::fs::copy(&tmp, &target).map(|_| ());
                    let _ = std::fs::remove_file(&tmp);
                    r
                });
                if let Ok(mut cache) = state.input_cache.lock() {
                    if cache.len() >= 64 {
                        cache.clear();
                    }
                    cache.insert(h, target.clone());
                }
                return Ok(target);
            }
            return Err(SolveError::CacheMiss(h));
        }
    }

    let inp = req
        .input
        .as_ref()
        .ok_or_else(|| SolveError::Failed("missing 'input' and 'input_hash'".to_string()))?;
    let inp_path = td.join("in.json");
    let inp_str = serde_json::to_string(inp)
        .map_err(|e| SolveError::Failed(format!("serialize input: {e}")))?;
    std::fs::write(&inp_path, inp_str)
        .map_err(|e| SolveError::Failed(format!("write input: {e}")))?;
    Ok(inp_path)
}

fn execute_solve(state: &Arc<WorkerState>, body: &[u8]) -> Result<Value, SolveError> {
    let req: SolveRequest = serde_json::from_slice(body)
        .map_err(|e| SolveError::Failed(format!("invalid JSON request: {e}")))?;

    let seq = state.req_seq.fetch_add(1, Ordering::Relaxed);
    let ts = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_nanos())
        .unwrap_or(0);
    let td = std::env::temp_dir().join(format!(
        "spade_w_{}_{}_{}",
        std::process::id(),
        seq,
        ts
    ));
    std::fs::create_dir_all(&td)
        .map_err(|e| SolveError::Failed(format!("create temp dir: {e}")))?;
    let _td_guard = TempDirGuard(td.clone());

    // Check/populate input_hash cache BEFORE acquiring thread permit so a cache miss returns 409 immediately!
    let inp_path = resolve_input_path(state, &req, &td)?;

    let req_threads = req.threads.clamp(1, state.max_threads);
    let _permit = state
        .budget
        .acquire(req_threads, Duration::from_secs(90))
        .map_err(SolveError::Failed)?;

    let out_path = td.join("out.json");
    let ratio_str = serde_json::to_string(&req.ratio)
        .map_err(|e| SolveError::Failed(format!("serialize ratio: {e}")))?;

    let mut cmd = Command::new(&state.bin_path);
    #[cfg(target_os = "windows")]
    {
        use std::os::windows::process::CommandExt;
        cmd.creation_flags(win_sys::ABOVE_NORMAL_PRIORITY_CLASS | win_sys::CREATE_NO_WINDOW);
    }
    cmd.arg(&inp_path)
        .arg("--ratio")
        .arg(&ratio_str)
        .arg("--mode")
        .arg(&req.mode)
        .arg("--time")
        .arg(format!("{:.3}", req.time_sec.max(0.1)))
        .arg("--threads")
        .arg(req_threads.to_string())
        .arg("--seed")
        .arg(req.seed.to_string())
        .arg("--out")
        .arg(&out_path);

    if let Some(pa) = &req.piece_angles {
        if !pa.is_null() {
            if let Ok(pa_s) = serde_json::to_string(pa) {
                if pa_s != "{}" {
                    cmd.arg("--piece-angles").arg(pa_s);
                }
            }
        }
    }
    if let Some(lk) = &req.locked {
        if lk.as_array().map(|a| !a.is_empty()).unwrap_or(false) {
            let lp = td.join("locked.json");
            let lk_s = serde_json::to_string(lk)
                .map_err(|e| SolveError::Failed(format!("serialize locked: {e}")))?;
            std::fs::write(&lp, lk_s)
                .map_err(|e| SolveError::Failed(format!("write locked: {e}")))?;
            cmd.arg("--locked").arg(&lp);
        }
    }
    if let Some(sbs) = &req.stitch_blocks {
        if !sbs.is_empty() {
            let mut sb_args: Vec<String> = Vec::with_capacity(sbs.len());
            for (bi, pls) in sbs.iter().enumerate() {
                let bp = td.join(format!("blk_{bi}.json"));
                let wrap = serde_json::json!({ "placements": pls });
                let s = serde_json::to_string(&wrap)
                    .map_err(|e| SolveError::Failed(format!("serialize stitch block: {e}")))?;
                std::fs::write(&bp, s)
                    .map_err(|e| SolveError::Failed(format!("write stitch block: {e}")))?;
                sb_args.push(bp.to_string_lossy().into_owned());
            }
            cmd.arg("--stitch").arg(sb_args.join(","));
        }
    }
    if let Some(st) = req.stale_sec {
        cmd.arg("--stale-sec").arg(format!("{:.3}", st));
    }
    if let Some(prof) = &req.profile {
        if !prof.is_empty() {
            cmd.arg("--profile").arg(prof);
        }
    }
    if let Some(sym) = &req.symmetry {
        if !sym.is_empty() {
            cmd.arg("--symmetry").arg(sym);
        }
    }
    if let Some(gap) = req.min_gap_mm {
        if gap.is_finite() && gap > 0.0 {
            cmd.arg("--min-gap").arg(format!("{:.4}", gap));
        }
    }
    if let Some(ws) = req.warm_step {
        if ws.is_finite() && ws > 0.0 && ws < 0.2 {
            cmd.arg("--warm-step").arg(format!("{:.5}", ws));
        }
    }

    let output = cmd
        .output()
        .map_err(|e| SolveError::Failed(format!("spawn {}: {e}", state.bin_path.display())))?;
    if !output.status.success() {
        let stderr = String::from_utf8_lossy(&output.stderr);
        let stdout = String::from_utf8_lossy(&output.stdout);
        return Err(SolveError::Failed(format!(
            "finals-nest exited {:?}: {} {}",
            output.status.code(),
            stderr.trim(),
            stdout.trim()
        )));
    }

    let stdout = String::from_utf8_lossy(&output.stdout);
    let last_line = stdout
        .lines()
        .rev()
        .find(|l| !l.trim().is_empty())
        .ok_or_else(|| SolveError::Failed("finals-nest returned empty stdout".to_string()))?;
    let telem: Value = serde_json::from_str(last_line)
        .map_err(|e| SolveError::Failed(format!("parse telemetry: {e}")))?;

    let out_txt = std::fs::read_to_string(&out_path)
        .map_err(|e| SolveError::Failed(format!("read out.json: {e}")))?;
    let out_json: Value = serde_json::from_str(&out_txt)
        .map_err(|e| SolveError::Failed(format!("parse out.json: {e}")))?;

    Ok(serde_json::json!({
        "placements": out_json.get("placements").cloned().unwrap_or(Value::Array(vec![])),
        "length_mm": telem.get("length_mm").and_then(Value::as_f64).unwrap_or(0.0),
        "util_pct": telem.get("util_pct").and_then(Value::as_f64).unwrap_or(0.0),
        "piece_area_mm2": telem.get("piece_area_mm2").and_then(Value::as_f64).unwrap_or(0.0),
        "sparrow_len_mm": telem.get("sparrow_len_mm").and_then(Value::as_f64).unwrap_or(0.0),
        "squeezed_mm": telem.get("squeezed_mm").and_then(Value::as_f64).unwrap_or(0.0),
        "max_viol_mm": telem.get("max_viol_mm").and_then(Value::as_f64).unwrap_or(0.0),
        "sec": telem.get("sec").and_then(Value::as_f64).unwrap_or(0.0),
        "host": state.host,
    }))
}

// ---------------------------------------------------------------------------
// Minimal Robust HTTP/1.1 Keep-Alive + Gzip Connection Handler
// ---------------------------------------------------------------------------

fn write_http_json(
    stream: &mut TcpStream,
    code: u16,
    reason: &str,
    payload: &Value,
    accept_gzip: bool,
    keep_alive: bool,
) -> bool {
    let raw = serde_json::to_vec(payload).unwrap_or_else(|_| b"{}".to_vec());
    let (body, is_gz) = if accept_gzip && raw.len() > 512 {
        let mut enc = GzEncoder::new(Vec::with_capacity(raw.len() / 4), Compression::fast());
        if enc.write_all(&raw).is_ok() {
            if let Ok(gz) = enc.finish() {
                (gz, true)
            } else {
                (raw, false)
            }
        } else {
            (raw, false)
        }
    } else {
        (raw, false)
    };
    let conn_hdr = if keep_alive { "keep-alive" } else { "close" };
    let enc_hdr = if is_gz { "Content-Encoding: gzip\r\n" } else { "" };
    let header = format!(
        "HTTP/1.1 {code} {reason}\r\nContent-Type: application/json\r\n{enc_hdr}Content-Length: {}\r\nConnection: {conn_hdr}\r\n\r\n",
        body.len()
    );
    let ok = stream.write_all(header.as_bytes()).is_ok()
        && stream.write_all(&body).is_ok()
        && stream.flush().is_ok();
    if !keep_alive || !ok {
        // Graceful TCP FIN on Windows Winsock2 (prevents RST / Errno 104 over high-RTT relays!)
        let _ = stream.shutdown(Shutdown::Write);
    }
    ok && keep_alive
}

fn handle_client(mut stream: TcpStream, state: Arc<WorkerState>) {
    let _ = stream.set_nodelay(true);
    let _ = stream.set_write_timeout(Some(Duration::from_secs(120)));

    let mut reader = BufReader::new(match stream.try_clone() {
        Ok(s) => s,
        Err(_) => return,
    });

    // Support HTTP/1.1 Keep-Alive so high-RTT Tailscale DERP relays reuse warm TCP connections!
    loop {
        let _ = stream.set_read_timeout(Some(Duration::from_secs(65)));
        let mut req_line = String::new();
        match reader.read_line(&mut req_line) {
            Ok(0) | Err(_) => return,
            Ok(_) => {}
        }
        let mut parts = req_line.split_whitespace();
        let method = parts.next().unwrap_or("").to_string();
        let raw_path = parts.next().unwrap_or("").to_string();
        let version = parts.next().unwrap_or("HTTP/1.1").to_string();
        let path = raw_path.split('?').next().unwrap_or(&raw_path).to_string();

        let mut content_len: usize = 0;
        let mut expect_continue = false;
        let mut req_gzip = false;
        let mut accept_gzip = false;
        let mut keep_alive = version.eq_ignore_ascii_case("HTTP/1.1");

        loop {
            let mut line = String::new();
            match reader.read_line(&mut line) {
                Ok(0) | Err(_) => return,
                Ok(_) => {
                    let trimmed = line.trim();
                    if trimmed.is_empty() {
                        break;
                    }
                    if let Some((k, v)) = trimmed.split_once(':') {
                        let kl = k.trim().to_ascii_lowercase();
                        let vl = v.trim().to_ascii_lowercase();
                        if kl == "content-length" {
                            content_len = vl.parse::<usize>().unwrap_or(0);
                        } else if kl == "expect" && vl.contains("100-continue") {
                            expect_continue = true;
                        } else if kl == "content-encoding" && vl.contains("gzip") {
                            req_gzip = true;
                        } else if kl == "accept-encoding" && vl.contains("gzip") {
                            accept_gzip = true;
                        } else if kl == "connection" {
                            if vl.contains("close") {
                                keep_alive = false;
                            } else if vl.contains("keep-alive") {
                                keep_alive = true;
                            }
                        }
                    }
                }
            }
        }

        if expect_continue {
            if stream.write_all(b"HTTP/1.1 100 Continue\r\n\r\n").is_err() || stream.flush().is_err() {
                return;
            }
        }

        if method == "GET" && path == "/health" {
            let (used_threads, active_jobs) = state.budget.snapshot();
            let st = state.stats.lock().map(|g| *g).unwrap_or_default();
            let resp = HealthResponse {
                ok: state.bin_path.is_file(),
                host: state.host.clone(),
                os: state.os,
                cpus: state.cpus,
                max_threads: state.max_threads,
                slots: state.max_threads,
                threads_per_slot: 1,
                used_threads,
                active_jobs,
                cpu_pct: (st.cpu_pct * 10.0).round() / 10.0,
                ram_free_mb: st.ram_free_mb,
                ram_total_mb: st.ram_total_mb,
                bin: state.bin_path.is_file(),
                completed_jobs: state.completed_jobs.load(Ordering::Relaxed),
                failed_jobs: state.failed_jobs.load(Ordering::Relaxed),
                uptime_sec: state.started_at.elapsed().as_secs(),
            };
            let stay = match serde_json::to_value(&resp) {
                Ok(val) => write_http_json(&mut stream, 200, "OK", &val, accept_gzip, keep_alive),
                Err(_) => false,
            };
            if !stay {
                return;
            }
            continue;
        }

        if method == "POST" && path == "/solve" {
            if content_len > 64 * 1024 * 1024 {
                write_http_json(
                    &mut stream,
                    413,
                    "Payload Too Large",
                    &serde_json::json!({"error": "payload too large"}),
                    false,
                    false,
                );
                return;
            }
            let mut raw_body = vec![0u8; content_len];
            if let Err(e) = reader.read_exact(&mut raw_body) {
                write_http_json(
                    &mut stream,
                    400,
                    "Bad Request",
                    &serde_json::json!({"error": format!("read body: {e}")}),
                    false,
                    false,
                );
                return;
            }
            let body = if req_gzip {
                let mut dec = GzDecoder::new(&raw_body[..]);
                let mut out = Vec::new();
                if let Err(e) = dec.read_to_end(&mut out) {
                    write_http_json(
                        &mut stream,
                        400,
                        "Bad Request",
                        &serde_json::json!({"error": format!("gunzip body: {e}")}),
                        false,
                        false,
                    );
                    return;
                }
                out
            } else {
                raw_body
            };

            // Clear read timeout while solver runs (can take >60s on deep solves)
            let _ = stream.set_read_timeout(None);
            let stay = match execute_solve(&state, &body) {
                Ok(val) => {
                    state.completed_jobs.fetch_add(1, Ordering::Relaxed);
                    write_http_json(&mut stream, 200, "OK", &val, accept_gzip, keep_alive)
                }
                Err(SolveError::CacheMiss(h)) => write_http_json(
                    &mut stream,
                    409,
                    "Conflict",
                    &serde_json::json!({"error": "input_cache_miss", "input_hash": h}),
                    false,
                    keep_alive,
                ),
                Err(SolveError::Failed(err)) => {
                    state.failed_jobs.fetch_add(1, Ordering::Relaxed);
                    write_http_json(
                        &mut stream,
                        500,
                        "Internal Server Error",
                        &serde_json::json!({"error": err}),
                        false,
                        keep_alive,
                    )
                }
            };
            if !stay {
                return;
            }
            continue;
        }

        let stay = write_http_json(
            &mut stream,
            404,
            "Not Found",
            &serde_json::json!({"error": "not found"}),
            false,
            keep_alive,
        );
        if !stay {
            return;
        }
    }
}

fn default_bin_path() -> PathBuf {
    let name = if cfg!(windows) {
        "finals-nest.exe"
    } else {
        "finals-nest"
    };
    if let Ok(exe) = std::env::current_exe() {
        if let Some(dir) = exe.parent() {
            let sibling = dir.join(name);
            if sibling.is_file() {
                return sibling;
            }
        }
    }
    Path::new(name).to_path_buf()
}

fn main() {
    #[cfg(target_os = "windows")]
    win_sys::disable_eco_qos_and_boost();

    let args: Vec<String> = std::env::args().collect();
    let get = |k: &str| -> Option<String> {
        args.iter()
            .position(|x| x == k)
            .and_then(|i| args.get(i + 1))
            .cloned()
    };

    let host = get("--host").unwrap_or_else(|| "0.0.0.0".to_string());
    let port: u16 = get("--port")
        .and_then(|s| s.parse().ok())
        .unwrap_or(8765);
    let cpus = std::thread::available_parallelism()
        .map(|n| n.get())
        .unwrap_or(4);
    let default_max = cpus.saturating_sub(2).max(1);
    let max_threads: usize = get("--max-threads")
        .and_then(|s| s.parse().ok())
        .unwrap_or(default_max)
        .clamp(1, cpus.max(1));
    let bin_path = get("--bin")
        .map(PathBuf::from)
        .unwrap_or_else(default_bin_path);
    let host_label = get("--name").unwrap_or_else(get_hostname);

    let os_name: &'static str = if cfg!(target_os = "windows") {
        "windows"
    } else if cfg!(target_os = "linux") {
        "linux"
    } else {
        "other"
    };

    let input_cache_dir = std::env::temp_dir().join("spade_inp_cache");
    let _ = std::fs::create_dir_all(&input_cache_dir);

    let state = Arc::new(WorkerState {
        host: host_label,
        os: os_name,
        cpus,
        max_threads,
        bin_path,
        budget: Arc::new(ThreadBudget::new(max_threads)),
        stats: Mutex::new(SysStats::default()),
        input_cache: Mutex::new(HashMap::new()),
        input_cache_dir,
        completed_jobs: AtomicU64::new(0),
        failed_jobs: AtomicU64::new(0),
        req_seq: AtomicUsize::new(0),
        started_at: Instant::now(),
    });

    // Background 1-second OS CPU% + RAM sampler
    {
        let st_ref = Arc::clone(&state);
        std::thread::spawn(move || {
            let mut prev = sample_cpu_ticks();
            loop {
                std::thread::sleep(Duration::from_millis(1000));
                let cur = sample_cpu_ticks();
                let cpu_pct = match (prev, cur) {
                    (Some((i0, t0)), Some((i1, t1))) if t1 > t0 => {
                        let di = i1.saturating_sub(i0) as f64;
                        let dt = t1.saturating_sub(t0) as f64;
                        ((1.0 - di / dt) * 100.0).clamp(0.0, 100.0)
                    }
                    _ => 0.0,
                };
                prev = cur;
                let (ram_free_mb, ram_total_mb) = sample_ram_mb();
                if let Ok(mut g) = st_ref.stats.lock() {
                    g.cpu_pct = cpu_pct;
                    g.ram_free_mb = ram_free_mb;
                    g.ram_total_mb = ram_total_mb;
                }
            }
        });
    }

    let addr = format!("{host}:{port}");
    let listener = TcpListener::bind(&addr)
        .unwrap_or_else(|e| panic!("failed to bind {addr}: {e}"));
    println!(
        "[finals-worker] listening on http://{addr} | host={} os={} cpus={} max_threads={} bin={} (exists={})",
        state.host,
        state.os,
        state.cpus,
        state.max_threads,
        state.bin_path.display(),
        state.bin_path.is_file()
    );

    for stream in listener.incoming() {
        match stream {
            Ok(s) => {
                let st = Arc::clone(&state);
                std::thread::spawn(move || handle_client(s, st));
            }
            Err(e) => {
                eprintln!("[finals-worker] accept error: {e}");
            }
        }
    }
}
