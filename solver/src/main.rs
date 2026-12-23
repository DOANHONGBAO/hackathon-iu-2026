mod block;
mod global;
mod inst;
mod rko;
use block::{Block, solve_block};
use global::*;
use inst::*;
use jagua_rs::Instant;
use std::time::Duration;

fn main() -> anyhow::Result<()> {
    let a: Vec<String> = std::env::args().collect();
    let get = |k: &str, d: &str| a.iter().position(|x| x == k).map(|i| a[i + 1].clone()).unwrap_or(d.to_string());
    let t0 = Instant::now();
    let rot = get("--rot", "180");
    let inst = Inst::load(&a[1], Rot::parse(&rot)?)?;
    let time: f32 = get("--time", "110").parse()?;
    let th: usize = get("--threads", "8").parse()?;
    let seed: u64 = get("--seed", "1").parse()?;
    let mode = get("--mode", "periodic");
    let at = |s: f32| t0 + Duration::from_secs_f32(s);
    let end = at(time);
    let ub = inst.l * inst.w / inst.set_area;
    let mut log = String::new();
    let mut note = |s: String| { log += &format!("{:.1}s {s}; ", t0.elapsed().as_secs_f32()); };

    // safety net first; a watchdog writes the best layout found so far if the search overruns or dies
    let out = get("--out", "out.json");
    let net = inst.shelves();
    let (nb, jb) = inst.export(&net);
    std::fs::write(&out, &jb)?;
    *BEST.lock().unwrap() = (nb, jb);
    if mode == "periodic" {
        let (o, f, hard) = (out.clone(), a[1].clone(), at(time + 1.5));
        std::thread::spawn(move || { while Instant::now() < hard { std::thread::sleep(Duration::from_millis(50)); } finish(&o, &f, ub, t0, "watchdog") });
        let (o, f) = (out.clone(), a[1].clone());
        std::panic::set_hook(Box::new(move |i| { eprintln!("{i}"); finish(&o, &f, ub, t0, "panic") }));
    }
    note(format!("shelves n={nb}"));
    if !inst.can_fit() {
        println!("{}", serde_json::json!({"file": a[1].rsplit(['/', '\\']).next(), "mode": mode, "rot": rot, "seed": seed, "n_search": nb, "n": nb, "ub": ub, "util": nb as f64 / ub, "sec": t0.elapsed().as_secs_f32(), "log": log + "a piece fits at no allowed angle"}));
        return Ok(());
    }

    let (n, pls): (usize, Vec<Pl>) = match mode.as_str() {
        "block" => {
            let k: usize = get("--k", "2").parse()?;
            let mut r: Vec<f64> = par(th, |i| solve_block(&inst, k, seed * 100 + i as u64, end, 0.0, None, 0.8).unwrap().density(&inst) * 100.0);
            r.sort_by(f64::total_cmp);
            println!("k={k} UB={ub:.2} w>={:.0} dens {}", inst.min_w, r.iter().map(|x| format!("{x:.2}")).collect::<Vec<_>>().join(" "));
            return Ok(());
        }
        // stock Sparrow, restarted from LBF for every n
        "cold" => {
            let mut best = lbf_max(&inst, seed)?;
            note(format!("lbf n={}", best.0));
            while Instant::now() < end {
                match stock(&inst, best.0 + 1, th, seed + best.0 as u64, end)? { Some(p) => { best = (best.0 + 1, p); note(format!("n={}", best.0)); } None => break }
            }
            best
        }
        "warm" | "lns" => n_plus_1(&inst, lbf_max(&inst, seed)?, th, seed, end, if mode == "lns" { Disrupt::Lns } else { Disrupt::Swap }, &mut note)?,
        // independent seeds, threads split over them
        "multi" => {
            let m = 4;
            let mut r = par(m, |i| { let s = seed + 1000 * i as u64; n_plus_1(&inst, lbf_max(&inst, s).unwrap(), (th / m).max(1), s, end, Disrupt::Swap, &mut |_| {}).unwrap() });
            note(format!("n per start {:?}", r.iter().map(|x| x.0).collect::<Vec<_>>()));
            r.sort_by_key(|x| x.0);
            r.pop().unwrap()
        }
        "rko" => rko::run(&inst, lbf_max(&inst, seed)?, th, seed, end),
        "rkosep" => { let s = rko::run(&inst, lbf_max(&inst, seed)?, th, seed, at(time * 0.3)); note(format!("rko n={}", s.0)); n_plus_1(&inst, s, th, seed, end, Disrupt::Swap, &mut note)? }
        "periodic" => periodic(&inst, th, seed, t0, time, &mut note)?,
        m => anyhow::bail!("unknown mode {m}"),
    };
    offer(&inst, &pls);
    let (nv, json) = std::mem::take(&mut *BEST.lock().unwrap());
    std::fs::write(&out, json)?;
    println!("{}", serde_json::json!({"file": a[1].rsplit(['/', '\\']).next(), "mode": mode, "rot": rot, "seed": seed, "n_search": n.max(nv), "n": nv, "ub": ub, "util": nv as f64 / ub, "sec": t0.elapsed().as_secs_f32(), "log": log}));
    std::process::exit(0); // do not wait for the watchdog
}

/// Best verified layout so far: (sets, output JSON)
static BEST: std::sync::Mutex<(usize, String)> = std::sync::Mutex::new((0, String::new()));

/// Verify a layout in f64 and keep it if it has more sets
pub fn offer(inst: &Inst, pls: &[Pl]) -> usize {
    let r = inst.export(&inst.shapes(pls));
    let n = r.0;
    let mut b = BEST.lock().unwrap();
    if n > b.0 { *b = r; }
    n
}

fn finish(out: &str, file: &str, ub: f64, t0: Instant, why: &str) {
    if let Ok(b) = BEST.try_lock() {
        let _ = std::fs::write(out, &b.1);
        println!("{}", serde_json::json!({"file": file.rsplit(['/', '\\']).next(), "mode": "periodic", "n_search": b.0, "n": b.0, "ub": ub, "util": b.0 as f64 / ub, "sec": t0.elapsed().as_secs_f32(), "log": why}));
    }
    std::process::exit(0);
}

pub fn par<T: Send>(m: usize, f: impl Fn(usize) -> T + Sync) -> Vec<T> {
    std::thread::scope(|s| { let f = &f; (0..m).map(|i| s.spawn(move || f(i))).collect::<Vec<_>>().into_iter().map(|h| h.join().unwrap()).collect() })
}

/// Unmodified Sparrow exploration (0.1 % shrink steps) for `n` sets until the strip is at most the fabric length
fn stock(inst: &Inst, n: usize, th: usize, seed: u64, end: Instant) -> anyhow::Result<Option<Vec<Pl>>> {
    use rand::SeedableRng;
    use sparrow::optimizer::{explore::exploration_phase, separator::Separator};
    use sparrow::util::{listener::DummySolListener, terminator::Terminator};
    struct T<'a> { end: Instant, hit: &'a std::sync::atomic::AtomicBool }
    impl Terminator for T<'_> {
        fn kill(&self) -> bool { self.hit.load(std::sync::atomic::Ordering::Relaxed) || Instant::now() > self.end }
        fn new_timeout(&mut self, _: Duration) {}
        fn timeout_at(&self) -> Option<Instant> { Some(self.end) }
    }
    struct L<'a> { l: f32, hit: &'a std::sync::atomic::AtomicBool }
    impl sparrow::util::listener::SolutionListener for L<'_> {
        fn report(&mut self, r: sparrow::util::listener::ReportType, s: &jagua_rs::probs::spp::entities::SPSolution) {
            if r == sparrow::util::listener::ReportType::ExplFeas && s.strip_width() <= self.l { self.hit.store(true, std::sync::atomic::Ordering::Relaxed); }
        }
    }
    let _ = DummySolListener;
    let hit = std::sync::atomic::AtomicBool::new(false);
    let (pls, w) = lbf(inst, n, seed)?;
    let mut prob = jagua_rs::probs::spp::entities::SPProblem::new(inst.sp(n, w))?;
    for (item_idx, d_transf) in pls { prob.place_item(jagua_rs::probs::spp::entities::SPPlacement { item_idx, d_transf }); }
    let mut cfg = sparrow::config::DEFAULT_SPARROW_CONFIG.expl_cfg;
    cfg.separator_config.n_workers = th;
    cfg.separator_config.log_level = log::Level::Debug;
    let mut sep = Separator::new(prob, rand::rngs::Xoshiro256PlusPlus::seed_from_u64(seed), cfg.separator_config);
    let sols = exploration_phase(&mut sep, &mut L { l: inst.inner_l(), hit: &hit }, &T { end, hit: &hit }, &cfg);
    let s = sols.last().unwrap();
    Ok((s.strip_width() <= inst.inner_l()).then(|| s.layout_snapshot().placed_items().values().map(|p| (p.item().idx(), p.d_transf())).collect()))
}

/// Warm-started N+1: add one set with minimal overlap, then separate at fixed fabric size
fn n_plus_1(inst: &Inst, mut best: (usize, Vec<Pl>), th: usize, seed: u64, end: Instant, dis: Disrupt, note: &mut dyn FnMut(String)) -> anyhow::Result<(usize, Vec<Pl>)> {
    note(format!("start n={}", best.0));
    let ub = (inst.l * inst.w / inst.set_area) as usize;
    while Instant::now() < end && best.0 < ub {
        let n = best.0 + 1;
        match attempt(inst, n, &best.1, &extra_set(inst, seed * 31 + n as u64), th, seed * 17 + n as u64, end, dis)? {
            Some(p) => { best = (n, p); note(format!("n={n}")); }
            None => break,
        }
    }
    Ok(best)
}

/// Proposed method: multi-start periodic blocks -> tile -> whole-fabric separation, n+1 search
fn periodic(inst: &Inst, th: usize, seed: u64, t0: Instant, time: f32, note: &mut dyn FnMut(String)) -> anyhow::Result<(usize, Vec<Pl>)> {
    let at = |s: f32| t0 + Duration::from_secs_f32(s);
    let now = || t0.elapsed().as_secs_f32();
    let per_set = inst.pieces.iter().map(|p| p.qty).sum::<usize>();
    let set_w = (inst.set_area / inst.w) as f32; // length of one set at 100 %
    let kmin = ((inst.min_w / (set_w * 1.12)).ceil() as usize).max(1);
    if kmin * per_set > 160 { note("pieces too small for blocks".into()); return Ok((0, vec![])); }
    let l = inst.inner_l();
    let n_max = (inst.l * inst.w / inst.set_area) as usize;
    if n_max == 0 { return Ok((0, vec![])); }
    let gap_try: f64 = std::env::var("GAP").ok().and_then(|v| v.parse().ok()).unwrap_or(0.9); // % density the whole-fabric stage can usually add
    // stage 1 (30 % of the time): two short independent starts per thread, k sets per block
    let t1 = time * 0.30;
    let mut blocks: Vec<Block> = par(th, |i| (0..2u64).filter_map(|r| {
        solve_block(inst, kmin + (i + r as usize) % 2, seed * 1000 + i as u64 * 10 + r, at(t1 * (r + 1) as f32 / 2.0), 0.0, None, 0.85).ok()
    }).collect::<Vec<_>>()).into_iter().flatten().collect();
    let rank = |b: &mut Vec<Block>| { b.sort_by(|x, y| y.density(inst).total_cmp(&x.density(inst))); b.truncate(24); };
    let show = |b: &[Block]| b.iter().take(3).map(|b| format!("k{} {:.2}%", b.k, b.density(inst) * 100.0)).collect::<Vec<_>>().join(", ");
    rank(&mut blocks);
    if blocks.is_empty() { return Ok((0, vec![])); }
    note(format!("stage1 {}", show(&blocks)));
    let cut = std::env::var("CUT").is_ok_and(|v| v == "1"); // n not a multiple of k: cut a window out of one block's pattern
    let start = |blocks: &[Block], n: usize| -> Vec<Pl> {
        let b = &blocks[0];
        if n % b.k != 0 { // fill up with copies of the best block of another size
            for o in blocks.iter().filter(|o| o.k != b.k) {
                for m in 1..=n / o.k { if (n - m * o.k) % b.k == 0 { return tile(inst, &[(b, (n - m * o.k) / b.k), (o, m)]); } }
            }
        }
        tile(inst, &[(b, n / b.k)])
    };
    let go = |blocks: &[Block], n: usize, sd: u64, dl: Instant| -> anyhow::Result<Option<Vec<Pl>>> {
        if cut && n % blocks[0].k != 0 {
            let (base, loose) = tile_cut(inst, &blocks[0], n);
            return attempt(inst, n, &base, &loose, th, sd, dl, Disrupt::Swap);
        }
        let base = start(blocks, n);
        let fresh: Vec<Pl> = (base.len() / per_set..n).flat_map(|j| extra_set(inst, sd + j as u64)).collect();
        attempt(inst, n, &base, &fresh, th, sd, dl, Disrupt::Swap)
    };
    const MAX_GLOBAL: usize = 2500; // pair matrix grows quadratically
    let mut best: (usize, Vec<Pl>) = (0, vec![]);
    let mut round = 0u64;
    loop {
        for b in blocks.iter().take(3) { let p = tile_exact(inst, b); let n = offer(inst, &p); if n > best.0 { best = (n, p); note(format!("n={n} (exact tiling)")); } }
        // take everything the current best block gives (usually well below a second)
        loop {
            let n = best.0 + 1;
            let fit = (l / (blocks[0].w / blocks[0].k as f32)) as usize;
            let n = n.max(fit);
            if n > fit || now() >= time || n * per_set > MAX_GLOBAL { break; }
            match go(&blocks, n, seed + round * 7 + n as u64, at((now() + time * 0.15).min(time)))? {
                Some(p) => { offer(inst, &p); best = (n, p); note(format!("n={n}")); }
                None => { note(format!("tile n={n} failed")); if best.0 + 1 < n { if let Some(p) = go(&blocks, n - 1, seed, at((now() + time * 0.15).min(time)))? { offer(inst, &p); best = (n - 1, p); note(format!("n={}", n - 1)); } } break; }
            }
        }
        let left = time - now();
        if best.0 >= n_max || left < 1.0 { break; }
        let gap = (best.0 + 1) as f64 * inst.set_area / (inst.l * inst.w) * 100.0 - blocks[0].density(inst) * 100.0;
        // n+1 is within reach of the whole-fabric search, or this is the last chance for it
        if best.0 > 0 && (best.0 + 1) * per_set <= MAX_GLOBAL && gap < gap_try && (round >= 1 || gap < gap_try / 2.0) {
            let chunk = if left < time * 0.35 { left } else { time * 0.22 };
            note(format!("global n={} gap {gap:.2}", best.0 + 1));
            if let Some(p) = go(&blocks, best.0 + 1, seed * 77 + round, at(now() + chunk))? { offer(inst, &p); best = (best.0 + 1, p); note(format!("n={} (global)", best.0)); continue; }
            if time - now() < 1.0 { break; }
        }
        // keep improving the most promising blocks
        round += 1;
        let t2 = at((now() + time * 0.16).min(time - 0.3));
        let top = blocks.len().min((th / 2).max(1));
        let fresh = std::env::var("FRESH").ok().and_then(|v| v.parse().ok()).unwrap_or(th / 4);
        let more = par(th, |i| if i >= th - fresh { solve_block(inst, kmin + (i + round as usize) % 2, seed * 3000 + round * 100 + i as u64, t2, 0.0, None, 0.85).unwrap() } else { solve_block(inst, blocks[i % top].k, seed * 2000 + round * 100 + i as u64, t2, 0.0, Some(&blocks[i % top]), 0.7).unwrap() });
        blocks.extend(more);
        rank(&mut blocks);
        note(format!("round{round} {}", show(&blocks)));
    }
    if best.0 == 0 { best = lbf_max(inst, seed)?; note("fallback".into()); }
    Ok(best)
}
