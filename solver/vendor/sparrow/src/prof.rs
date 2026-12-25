//! Cycle counters for profiling (feature `prof`; free otherwise)
use std::sync::atomic::{AtomicU64, Ordering::Relaxed};
pub const N: usize = 20;
pub const NAMES: [&str; N] = ["total", "eval", "transform", "surrogate", "poly", "quantify", "move_item(update tracker)", "copies(load/save/restore)", "change_period/reset", "weights", "partner", "eval_new",
    // outside `total`; shares are still relative to it
    "explore", "hop", "compact", "compact: pairs", "compact: solve", "end stage", "end stage: solve", "end stage: pairs (180)"];
/// Counters of one thread: nobody else writes them, so no locked instructions are needed
#[repr(align(128))] struct Set([AtomicU64; N], [AtomicU64; N]);
static S: [Set; 256] = [const { Set([const { AtomicU64::new(0) }; N], [const { AtomicU64::new(0) }; N]) }; 256];
static NEXT: AtomicU64 = AtomicU64::new(0);
thread_local! { static ME: usize = NEXT.fetch_add(1, Relaxed) as usize % 256; }
#[inline(always)] pub fn now() -> u64 { if cfg!(feature = "prof") { unsafe { std::arch::x86_64::_rdtsc() } } else { 0 } }
#[inline(always)] pub fn add(i: usize, t: u64) { if cfg!(feature = "prof") { let d = now() - t; ME.with(|m| { let s = &S[*m]; s.0[i].store(s.0[i].load(Relaxed) + d, Relaxed); s.1[i].store(s.1[i].load(Relaxed) + 1, Relaxed); }); } }
pub fn show() { if cfg!(feature = "prof") {
    let sum = |f: &dyn Fn(&Set) -> u64| S.iter().map(f).sum::<u64>();
    let tot = sum(&|s| s.0[0].load(Relaxed)).max(1) as f64;
    for i in 0..N { let (t, c) = (sum(&|s| s.0[i].load(Relaxed)), sum(&|s| s.1[i].load(Relaxed))); eprintln!("PROF {:28} {:5.1}%  calls {c}  cycles/call {}", NAMES[i], t as f64 / tot * 100.0, t / c.max(1)); }
} }
