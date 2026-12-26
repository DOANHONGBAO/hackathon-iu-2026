mod block;
mod compact;
mod endlp;
mod ends;
mod global;
mod lp;
#[allow(dead_code)] mod lp2;
mod inst;
mod rko;
use block::{Block, solve_block, solve_block_sym};
use global::*;
use inst::*;
use jagua_rs::Instant;
use std::time::Duration;

fn main() -> anyhow::Result<()> {
    let a: Vec<String> = std::env::args().collect();
    let get = |k: &str, d: &str| a.iter().position(|x| x == k).map(|i| a[i + 1].clone()).unwrap_or(d.to_string());
    let t0 = Instant::now();
    if a.iter().any(|x| x == "--fast") { sparrow::eval::fast::ON.store(true, std::sync::atomic::Ordering::Relaxed); }
    sparrow::sample::OPT.store(block::on("OPTS", false), std::sync::atomic::Ordering::Relaxed); // search speed-ups by LVThuc
    if block::on("FIRST", block::quick()) { sparrow::eval::fast::FIRST.store(true, std::sync::atomic::Ordering::Relaxed); }
    if block::on("CD2", block::quick()) { sparrow::eval::fast::CD2.store(true, std::sync::atomic::Ordering::Relaxed); }
    let inst = Inst::load(&a[1])?;
    // --coarse 0,90,180,270: first search with these angles only, then free rotation (free-rotation instances only)
    let ca = get("--coarse", "");
    let coarse = if ca.is_empty() || !inst.rots.is_empty() { None } else { Some(Inst::load_rot(&a[1], Some(ca.split(',').map(|x| x.parse().unwrap()).collect()))?) };
    let time: f32 = get("--time", "110").parse()?;
    let th: usize = get("--threads", "8").parse()?;
    let seed: u64 = get("--seed", "1").parse()?;
    let mode = get("--mode", "periodic");
    let at = |s: f32| t0 + Duration::from_secs_f32(s);
    let end = at(time);
    let ub = inst.l * inst.wr / inst.set_area;
    let mut log = String::new();
    let mut note = |s: String| { log += &format!("{:.1}s {s}; ", t0.elapsed().as_secs_f32()); };

    // safety net first; a watchdog writes the best layout found so far if the search overruns or dies
    let out = get("--out", "out.json");
    let net = inst.shelves();
    let (nb, jb) = inst.export(&net);
    std::fs::write(&out, &jb)?;
    *BEST.lock().unwrap() = (nb, jb);
    if mode == "periodic" {
        let (o, f, hard) = (out.clone(), a[1].clone(), at(time + 1.5 + std::env::var("EXT").ok().and_then(|v| v.parse::<f32>().ok()).unwrap_or(0.0)));
        std::thread::spawn(move || { while Instant::now() < hard { std::thread::sleep(Duration::from_millis(50)); } finish(&o, &f, ub, t0, "watchdog") });
        let (o, f) = (out.clone(), a[1].clone());
        std::panic::set_hook(Box::new(move |i| { eprintln!("{i}"); finish(&o, &f, ub, t0, "panic") }));
    }
    note(format!("shelves n={nb}"));

    let (n, pls): (usize, Vec<Pl>) = match mode.as_str() {
        "info" => { // collision shapes (inflated + simplified) for checking how much area simplification adds
            println!("{}", serde_json::json!(inst.items.iter().zip(&inst.pieces).map(|(i, p)| serde_json::json!({"qty": p.qty, "orig": p.verts, "cd": i.shape_cd().vertices().iter().map(|v| [v.0, v.1]).collect::<Vec<_>>()})).collect::<Vec<_>>()));
            return Ok(());
        }
        "sheet" => { // dev: squeeze a finished layout (--layout file) with all pieces moving
            let j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(get("--layout", ""))?)?;
            let pls: Vec<Pl> = j["placements"].as_array().unwrap().iter().map(|p| {
                let i = inst.pieces.iter().position(|q| q.id == p["piece_id"].as_str().unwrap()).unwrap();
                let v: Vec<[f64; 2]> = serde_json::from_value(p["vertices"].clone()).unwrap(); let o = &inst.pieces[i].verts;
                let m = (1..o.len()).max_by(|a, b| (o[*a][0] - o[0][0]).hypot(o[*a][1] - o[0][1]).total_cmp(&(o[*b][0] - o[0][0]).hypot(o[*b][1] - o[0][1]))).unwrap();
                let a = (v[m][1] - v[0][1]).atan2(v[m][0] - v[0][0]) - (o[m][1] - o[0][1]).atan2(o[m][0] - o[0][0]);
                let q = inst.place(&(i, jagua_rs::geometry::DTransformation::new(a as f32, (0.0, 0.0)))).0[0];
                (i, jagua_rs::geometry::DTransformation::new(a as f32, ((v[0][0] - q[0]) as f32, (v[0][1] - q[1]) as f32)))
            }).collect();
            let len = pls.iter().map(|p| { let (s, c) = p.1.rotation().sin_cos(); inst.items[p.0].shape_cd().vertices().iter().map(|v| v.0 * c - v.1 * s + p.1.translation().0).fold(f32::MIN, f32::max) }).fold(f32::MIN, f32::max) + inst::SEP / 2.0 + 0.01;
            let t = Instant::now();
            let (q, l) = compact::squeeze_sheet(&inst, &pls, len, 0.0, get("--tr", "4").parse()?, get("--exact", "1") == "1", &|| t.elapsed().as_secs_f32() > time);
            let e = inst.export(&inst.shapes(&q)); std::fs::write(&out, &e.1)?;
            println!("SHEET pieces {} length {len:.2} -> {l:.2}, shorter by {:.2} mm in {:.1} s, complete sets {}", pls.len(), len - l, t.elapsed().as_secs_f32(), e.0);
            std::process::exit(0);
        }
        "more" => { // dev: ways to go on from finished blocks (--blocks file), the best `--nb` of them, `--hop` seconds each
            let bs = ends::load_blocks(&get("--blocks", ""))?; let (nb, s): (usize, f32) = (get("--nb", "2").parse()?, get("--hop", "40").parse()?);
            let d = block::Hop::default();
            par(th, |i| for j in (i..nb.min(bs.len())).step_by(th) {
                let b = &bs[j]; let q = || Instant::now() + Duration::from_secs_f32(s); let sd = seed * 100 + j as u64;
                let two = block::double(b);
                let r = [block::hop_with(&inst, b, sd, q(), d), block::hop_with(&inst, &two, sd, q(), d), block::hop_with(&inst, b, sd, q(), block::Hop { sym: false, ..d }),
                    // the overlap search instead of local moves, from the block and from two copies
                    block::solve_block(&inst, b.k, sd, q(), 0.0, Some(b), 0.8).map(|c| compact::compact(&inst, &c, Instant::now() + Duration::from_secs(5))),
                    block::solve_block(&inst, two.k, sd, q(), 0.0, Some(&two), 0.8).map(|c| compact::compact(&inst, &c, Instant::now() + Duration::from_secs(5)))];
                println!("HOPT {:.2} {}   sym {} {}", b.density(&inst) * 100.0, r.iter().map(|r| format!("{:.2}", r.as_ref().unwrap().density(&inst) * 100.0)).collect::<Vec<_>>().join(" "), compact::is_sym(&inst, b), compact::is_sym(&inst, &two));
            });
            return Ok(());
        }
        "bench" => { // dev: a fixed number of hopping tries from saved blocks, one thread each: the same result and less time is a speed-up
            let bs = ends::load_blocks(&get("--blocks", ""))?; let (nb, m): (usize, u32) = (get("--nb", "2").parse()?, get("--tries", "4000000000").parse()?); let secs: f32 = get("--secs", "1e5").parse()?;
            let u = block::Hop::usual(); let ev = |k: &str, d: f32| std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d);
            let u = block::Hop { best_of: ev("XBEST", 1.0) as usize, kick: ev("KICK", 0.0), chain: ev("CHAIN", 0.0) as u32, twist: ev("TWIST", 0.0) as f64, big: ev("BIGMV", 0.0) as f64, pat: ev("PAT", u.pat as f32) as usize, size: (ev("SZLO", u.size.0), ev("SZHI", u.size.1)), temp: ev("HTEMP", u.temp), ..u };
            let done = std::sync::Mutex::new(vec![]);
            let r = par(th, |i| (i..nb.min(bs.len())).step_by(th).map(|j| { let t = Instant::now(); let b = block::hop_with(&inst, &bs[j], seed * 100 + j as u64, Instant::now() + Duration::from_secs_f32(secs), block::Hop { dbl: std::env::var("HDBL").map_or(u.dbl, |v| v.parse().unwrap()), cap: block::caps(u.cap), cut: block::on("CUT", u.cut), fixed: std::env::var("FIXED").is_ok(), max_tries: m, smp: block::smp(u.smp), ..u }).unwrap(); done.lock().unwrap().push(b.clone()); (j, bs[j].k, bs[j].density(&inst) * 100.0, b.density(&inst) * 100.0, t.elapsed().as_secs_f32()) }).collect::<Vec<_>>());
            for (j, k, a, b, t) in r.into_iter().flatten() { println!("BENCH {j} k{k} {a:.4} {b:.4} {t:.3}"); }
            let f = get("--save", ""); if !f.is_empty() { ends::save_blocks(&f, &done.lock().unwrap()); }
            sparrow::prof::show();
            std::process::exit(0);
        }
        "accept" => { // dev: how far the walk may drift from the best block (--blocks file), `--hop` seconds each
            let bs = ends::load_blocks(&get("--blocks", ""))?; let (nb, s): (usize, f32) = (get("--nb", "2").parse()?, get("--hop", "40").parse()?);
            let d = block::Hop::default();
            let b = block::Hop { lmax: 1.0, emax: 2.5, ..d };
            let v = [d, d, b, block::Hop { pat: 10, ..b }, block::Hop { pat: 25, ..b }, block::Hop { emax: 1.5, ..b }, block::Hop { size: (0.02, 0.1), ..b }];
            let jobs: Vec<(usize, usize)> = (0..nb.min(bs.len())).flat_map(|j| (0..v.len()).map(move |x| (j, x))).collect();
            let nx = std::sync::atomic::AtomicUsize::new(0); let res = std::sync::Mutex::new(vec![vec![0.0; v.len()]; nb]);
            par(th, |_| while let Some(&(j, x)) = jobs.get(nx.fetch_add(1, std::sync::atomic::Ordering::Relaxed)) {
                let q = |s: f32| Instant::now() + Duration::from_secs_f32(s); let sd = seed * 100 + j as u64;
                // variant 0: as in the arena, short slices that all begin at the best block
                let b = if x == 0 { let m = (s / 5.0).round() as u64; (0..m).fold(bs[j].clone(), |b, i| block::hop_with(&inst, &b, sd * 100 + i, q(s / m as f32), v[0]).unwrap()) } else { block::hop_with(&inst, &bs[j], sd, q(s), v[x]).unwrap() };
                res.lock().unwrap()[j][x] = b.density(&inst) * 100.0;
            });
            for (j, r) in res.lock().unwrap().iter().enumerate().take(bs.len()) { println!("ACC {:.2} {}", bs[j].density(&inst) * 100.0, r.iter().map(|x| format!("{x:.2}")).collect::<Vec<_>>().join(" ")); }
            return Ok(());
        }
        "sq" => return ends::dev_sq(&a[1], &get("--layout", ""), time, seed, th),
        "ends" => return ends::dev(&a[1], &get("--blocks", ""), th, seed, time, &get("--method", "old"), &get("--margins", "0.5"), get("--b", "0").parse()?, &out),
        "block" => {
            let k: usize = get("--k", "2").parse()?;
            let mut r: Vec<f64> = par(th, |i| {
                let b = solve_block_sym(coarse.as_ref().unwrap_or(&inst), k, seed * 100 + i as u64, end, 0.0, None, 0.8, std::env::args().any(|a| a == "--sym")).unwrap();
                if std::env::var("CKPT").is_ok() {
                    let c = block::CK.take(); let f = compact::compact(&inst, &b, Instant::now() + Duration::from_secs(5));
                    let v: Vec<String> = c.iter().map(|x| format!("{:.2}/{:.2}", x.density(&inst) * 100.0, compact::compact(&inst, x, Instant::now() + Duration::from_secs(5)).density(&inst) * 100.0)).collect();
                    eprintln!("TRACE {} final {:.2}/{:.2}", v.join(" "), b.density(&inst) * 100.0, f.density(&inst) * 100.0);
                }
                if let Some(t) = std::env::var("HOPT").ok().and_then(|v| v.parse::<f32>().ok()) { // hopping against a second long search, from the same block
                    let q = |t: f32| Instant::now() + Duration::from_secs_f32(t);
                    // the same start as in the arena: symmetric search only, then a compaction that keeps or drops the symmetry
                    let mut run = block::Run::new(coarse.as_ref().unwrap_or(&inst), k, seed * 100 + i as u64, 0.0, None, true).unwrap();
                    let t0 = Instant::now(); run.explore(t0, q(8.0)).unwrap();
                    let raw = run.block().unwrap_or(b.clone());
                    let (t1, bn) = (Instant::now(), compact::compact(&inst, &raw, q(9.0))); let (t2, bs) = (Instant::now(), compact::compact_with(&inst, &raw, q(9.0), compact::Opt { sym: true, ..Default::default() }));
                    eprintln!("CMPSYM {:.2} free {:.2} in {:.2}s, symmetric {:.2} in {:.2}s {}", raw.density(&inst) * 100.0, bn.density(&inst) * 100.0, (t2 - t1).as_secs_f32(), bs.density(&inst) * 100.0, t2.elapsed().as_secs_f32(), compact::is_sym(&inst, &bs));
                    let b = bs;
                    let d = block::Hop::default();
                    let v: Vec<String> = [(d, 1.0), (block::Hop { dig: 0.15, ..d }, 1.0), (block::Hop { dig: 0.3, ..d }, 1.0), (block::Hop { dig: 0.3, xch: 0.2, ..d }, 1.0), (block::Hop { hole: 0.5, ..d }, 1.0)].iter().map(|(o, f)| { let m = block::hop_with(&inst, &b, seed * 100 + i as u64, q(t * f), *o).unwrap(); let m = if *f < 1.0 { block::hop_with(&inst, &m, seed * 100 + 50 + i as u64, q(t * (1.0 - f)), d).unwrap() } else { m }; format!("{:.2}", m.density(&inst) * 100.0) }).collect();
                    eprintln!("HOPT {:.2} {}", b.density(&inst) * 100.0, v.join(" "));
                }
                if std::env::var("CMPT").is_ok() { // compare compaction settings on the same block
                    let v: Vec<String> = [(1.5, 8.0, 0), (1.5, 16.0, 0), (1.5, 32.0, 0), (1.5, 64.0, 0), (1.0, 16.0, 0), (1.0, 32.0, 0), (1.0, 64.0, 0), (2.0, 32.0, 0)].iter().map(|(rf, tr0, jig)| {
                        let t = Instant::now(); let c = compact::compact_with(&inst, &b, t + Duration::from_secs(60), compact::Opt { rf: *rf, tr0: *tr0, jig: *jig, ..Default::default() });
                        format!("{:.3}@{:.2}", c.density(&inst) * 100.0, t.elapsed().as_secs_f32()) }).collect();
                    eprintln!("CMPT {:.3} {}", b.density(&inst) * 100.0, v.join(" "));
                }
                let b = if std::env::args().any(|a| a == "--compact") { compact::compact(&inst, &b, end + Duration::from_secs(20)) } else { b };
                if let Ok(d) = std::env::var("DUMP") { // blocks as polygons, for compaction experiments
                    let j = serde_json::json!({"w": b.w, "k": k, "W": inst.wr, "set_area": inst.set_area, "free": inst.rots.is_empty(), "polys": inst.shapes(&b.pls).iter().map(|s| &s.1).collect::<Vec<_>>()});
                    std::fs::write(format!("{d}_{i}.json"), j.to_string()).unwrap();
                }
                b.density(&inst) * 100.0
            });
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
        "rowplan" => { let r = Rows::plan(&a[1], get("--loss", "0").parse()?)?; println!("{}", serde_json::json!(r.map(|r| serde_json::json!({"ids": r.ids, "w": r.w, "cap": r.cap, "gain": r.gain, "strips": r.fixed.len()})))); return Ok(()); }
        "periodic" => {
            // --rows G: strips in rows of their own when that promises at least G more sets
            let g: f64 = get("--rows", "1e9").parse()?;
            let rows = if g < 1e8 { Rows::plan(&a[1], get("--loss", "0.003").parse()?)?.filter(|r| r.gain >= g) } else { None };
            if let Some(r) = rows {
                let r = std::sync::Arc::new(r);
                note(format!("rows of {:?}: width {:.1}, at most {} sets, gain {:.2}", r.ids, r.w, r.cap, r.gain));
                let part = Inst::load_part(&a[1], None, Some(r.clone()))?;
                let pc = if coarse.is_some() { Some(Inst::load_part(&a[1], Some(ca.split(',').map(|x| x.parse().unwrap()).collect()), Some(r.clone()))?) } else { None };
                let (n, p) = periodic(&part, pc.as_ref(), th, seed, t0, time, &mut note)?;
                offer(&part, &p);
                (n, vec![])
            } else { periodic(&inst, coarse.as_ref(), th, seed, t0, time, &mut note)? }
        }
        m => anyhow::bail!("unknown mode {m}"),
    };
    offer(&inst, &pls);
    let (nv, json) = std::mem::take(&mut *BEST.lock().unwrap());
    std::fs::write(&out, json)?;
    println!("{}", serde_json::json!({"file": a[1].rsplit(['/', '\\']).next(), "mode": mode, "seed": seed, "n_search": n.max(nv), "n": nv, "ub": ub, "util": nv as f64 / ub, "sec": t0.elapsed().as_secs_f32(), "log": log}));
    std::process::exit(0); // do not wait for the watchdog
}

/// Best verified layout so far: (sets, output JSON)
static BEST: std::sync::Mutex<(usize, String)> = std::sync::Mutex::new((0, String::new()));

/// Verify a layout in f64 and keep it if it has more sets
pub fn offer(inst: &Inst, pls: &[Pl]) -> usize {
    if !inst.rots.is_empty() { for (i, dt) in pls { let d = dt.rotation().to_degrees().rem_euclid(360.0); if inst.rots.iter().all(|a| { let e = (d - a.rem_euclid(360.0)).abs(); e.min(360.0 - e) > 0.01 }) { eprintln!("BADROT piece {i} {d}\n{}", std::backtrace::Backtrace::force_capture()); break; } } }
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
    let ub = (inst.l * inst.wr / inst.set_area) as usize;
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
fn periodic(inst: &Inst, coarse: Option<&Inst>, th: usize, seed: u64, t0: Instant, time: f32, note: &mut dyn FnMut(String)) -> anyhow::Result<(usize, Vec<Pl>)> {
    let at = |s: f32| t0 + Duration::from_secs_f32(s);
    let now = || t0.elapsed().as_secs_f32();
    let per_set = inst.pieces.iter().map(|p| p.qty).sum::<usize>();
    let set_w = (inst.set_area / inst.wr) as f32; // length of one set at 100 %
    let kmin = ((inst.min_w / (set_w * 1.12)).ceil() as usize).max(1);
    if kmin * per_set > 160 { note("pieces too small for blocks".into()); return Ok((0, vec![])); }
    let l = inst.inner_l();
    let n_max = ((inst.l * inst.wr / inst.set_area) as usize).min(inst.cap);
    if n_max == 0 { return Ok((0, vec![])); }
    let gap_try: f64 = std::env::var("GAP").ok().and_then(|v| v.parse().ok()).unwrap_or(0.9); // % density the whole-fabric stage can usually add
    let has = |f: &str| std::env::args().any(|a| a == f);
    let (sym, loose, tpar, hop) = (has("--sym") && inst.half_turn(), has("--loose"), has("--par"), has("--hop"));
    let ends = has("--ends");
    let cmp = hop || has("--compact");
    // search until shortly before `dl`, then compact all pieces together
    let with_cmp = |dl: Instant, f: &dyn Fn(Instant) -> anyhow::Result<Block>| -> anyhow::Result<Block> {
        if !cmp { return f(dl); }
        let dl = dl.min(at(time - 0.8)); // one compaction step can take a while on a slow machine
        let b = f(dl - Duration::from_secs_f32((time * 0.02).min(2.5)))?;
        Ok(compact::compact(inst, &b, dl))
    };
    // stage 1 (30 % of the time): two short independent starts per thread, k sets per block
    let t1 = time * 0.30;
    let ks: Vec<(usize, bool)> = if sym {
        let k = 2 * kmin.div_ceil(2);
        // sets per block of successive starts, on top of the smallest even number (KS=0,0,2,0; p1: one set without the half turn)
        std::env::var("KS").map(|v| v.split(',').map(|x| match x.strip_prefix('p') { Some(q) => { let q: usize = q.parse().unwrap(); if q >= kmin { (q, false) } else { (k, true) } } None => (k + x.parse::<usize>().unwrap(), true) }).collect()).unwrap_or(vec![(k, true), (k, true), (k + 2, true), (k, true)])
    } else { vec![(kmin, false), (kmin + 1, false)] };
    let arena = has("--race").then(|| block::Arena::new(inst, coarse, ks, seed, std::env::var("PROBE").ok().and_then(|v| v.parse().ok()).unwrap_or(if has("--fast") { 2.0 } else { 4.0 }), at(time * std::env::var("HOPAT").ok().and_then(|v| v.parse().ok()).unwrap_or(0.3)), at(time), th));
    if let (Some(a), Ok(f)) = (&arena, std::env::var("ONLYBLK")) { // dev: starts and hopping only, the blocks go to this file
        a.advance(th, at(time));
        let mut b = a.blocks(); b.sort_by(|x, y| y.density(inst).total_cmp(&x.density(inst)));
        ends::save_blocks(&f, &b); note(a.stats());
        return Ok((0, vec![]));
    }
    let mut blocks: Vec<Block> = if let Some(a) = &arena {
        a.advance(th, at(t1));
        a.blocks()
    } else { par(th, |i| (0..2u64).filter_map(|r| {
        let k = kmin + (i + r as usize) % 2;
        let k = if sym && !(has("--semi") && (i + r as usize) % 2 == 0) { 2 * ((k + 1) / 2).max(1) } else { k };
        with_cmp(at(t1 * (r + 1) as f32 / 2.0), &|dl| solve_block_sym(coarse.unwrap_or(inst), k, seed * 1000 + i as u64 * 10 + r, dl, 0.0, None, 0.85, sym)).ok()
    }).collect::<Vec<_>>()).into_iter().flatten().collect() };
    let rank = |b: &mut Vec<Block>| { b.sort_by_cached_key(|x| std::cmp::Reverse((x.worth(inst) * 1e9) as i64)); b.truncate(24); };
    let show = |b: &[Block]| b.iter().take(3).map(|b| format!("k{} {:.2}%", b.k, b.density(inst) * 100.0)).collect::<Vec<_>>().join(", ");
    rank(&mut blocks);
    if blocks.is_empty() { return Ok((0, vec![])); }
    note(format!("stage1 {}", show(&blocks)));
    let start = |blocks: &[Block], n: usize| -> Vec<Pl> {
        let b = &blocks[0];
        if n % b.k != 0 { // fill up with copies of the best block of another size
            for o in blocks.iter().filter(|o| o.k != b.k) {
                for m in 1..=n / o.k { if (n - m * o.k) % b.k == 0 { return tile(inst, &[(b, (n - m * o.k) / b.k), (o, m)]); } }
            }
        }
        tile(inst, &[(b, n / b.k)])
    };
    let go = |blocks: &[Block], n: usize, sd: u64, dl: Instant, best_n: usize| -> anyhow::Result<Option<Vec<Pl>>> {
        let base = start(blocks, n);
        let fresh: Vec<Pl> = (base.len() / per_set..n).flat_map(|j| extra_set(inst, sd + j as u64)).collect();
        if tpar && best_n > 0 { // one independent search per thread: different blocks lead the tiling
            let starts: Vec<_> = (0..th).map(|i| {
                let mut b = blocks[..blocks.len().min(4)].to_vec(); let m = b.len(); b.rotate_left(i % m);
                let base = start(&b, n);
                let fresh: Vec<Pl> = (base.len() / per_set..n).flat_map(|j| extra_set(inst, sd + 100 * i as u64 + j as u64)).collect();
                (base, fresh)
            }).collect();
            return Ok(attempt_par(inst, n, &starts, sd, dl));
        }
        attempt(inst, n, &base, &fresh, th, sd, dl, Disrupt::Swap)
    };
    const MAX_GLOBAL: usize = 2500; // pair matrix grows quadratically
    let mut best: (usize, Vec<Pl>) = (0, vec![]);
    let mut round = 0u64;
    let mut plans: (usize, Vec<ends::Plan>) = (0, vec![]);
    let mut pool = ends::Pool::default(); // ends of symmetric patterns, kept from round to round
    let mut was_far = false;
    let envf = |k: &str, d: f32| std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d);
    let tend = envf("TEND", 0.22); // share of the time kept for the last end stage
    let pooled = sym && std::env::var("OLDENDS").is_err();
    // spare fabric (%) from which the end stage starts at once / in its last turn; the whole-sheet squeeze gives about 0.25 % back
    let (sp1, sp2) = if pooled { (envf("SP1", 0.2), envf("SP2", -0.15)) } else { (0.2, 0.03) };
    let stall = envf("STALL", 1e9) as usize; // rounds without a better leading block after which the ends get a turn early
    let stop = (envf("STOPAT", 9.0), envf("STOPGAP", 0.5));
    let (mut lead, mut flat) = (0.0f64, 0usize);
    loop {
        { let d = blocks[0].density(inst) * 100.0; if d > lead + 0.02 { lead = d; flat = 0; } else { flat += 1; } }
        if ends { // same order as below, but the N+1 search works on the two fabric ends only
            for b in blocks.iter().take(3) { let p = tile_exact(inst, b); let n = offer(inst, &p); if n > best.0 { best = (n, p); note(format!("n={n} (exact tiling)")); } }
            let mut miss = usize::MAX;
            loop { // quick wins
                let fit = ((l / (blocks[0].w / blocks[0].k as f32)) as usize).min(n_max);
                let n = (best.0 + 1).max(fit.min(miss - 1));
                if n > fit || n >= miss || now() >= time || n * per_set > MAX_GLOBAL { break; }
                // little room: the end stage does this better, and this search would take its time (all of it near the end of the run)
                let room = (l / (n as f32 * blocks[0].w / blocks[0].k as f32) - 1.0) * 100.0;
                if arena.is_some() && n == best.0 + 1 && best.0 > 0 && room < 2.0 { break; }
                match go(&blocks, n, seed + round * 7 + n as u64, at((now() + time * 0.025).min(time)), best.0)? { Some(p) => { offer(inst, &p); best = (n, p); note(format!("n={n}")); } None => miss = n }
            }
            let left = time - now();
            if best.0 >= n_max || left < 1.0 { break; }
            let n = best.0 + 1;
            let spare = (l / (n as f32 * blocks[0].w / blocks[0].k as f32) - 1.0) * 100.0; // % of the fabric the pattern does not need for n sets
            if best.0 > 0 && n * per_set <= MAX_GLOBAL && (if arena.is_some() { spare > sp1 || spare > sp2 && (left < time * (tend + 0.01) || flat >= stall) } else { (spare > 0.3 || left < time * 0.3) && spare > -gap_try as f32 }) {
                let dl = at((now() + if left < time * 0.35 { left } else { time * 0.2 }).min(time - 0.3));
                note(format!("ends n={n} spare {spare:.2}%"));
                // ends that stay far too long (n not a multiple of k, few large pieces): the whole-fabric search gets the next turn
                let far = if pooled { pool.sets() == n && pool.length() - l > 60.0 && !was_far } else { plans.0 == n && !plans.1.is_empty() && plans.1[0].length() - l > 40.0 };
                was_far = far;
                let r = if far { plans.1.clear(); go(&blocks, n, seed * 77 + round, dl, best.0)? } else if spare > sp2 {
                    if pooled && compact::is_sym(inst, &blocks[0]) { ends::caps_pool(inst, &blocks, n, th, seed * 77 + round, dl, std::env::var("CMPLOG").is_ok(), &mut pool)? } else {
                    if plans.0 != n { plans = (n, vec![]); }
                    ends::caps_more(inst, &blocks, n, th, seed * 77 + round, dl, std::env::var("CMPLOG").is_ok(), &mut plans.1)?.map(|x| x.0) }
                } else { go(&blocks, n, seed * 77 + round, dl, best.0)? };
                if pooled && pool.sets() == n { note(format!("{:.0} mm too long", pool.length() - l)); }
                if let Some(p) = r { offer(inst, &p); best = (n, p); note(format!("n={n} (ends)")); continue; }
                if let (Some(p), true) = (plans.1.first(), plans.0 == n) { note(format!("{:.0} mm too long", p.length() - l)); }
                if time - now() < 1.0 { break; }
            }
        } else {
        for b in blocks.iter().take(3) { let p = tile_exact(inst, b); let n = offer(inst, &p); if n > best.0 { best = (n, p); note(format!("n={n} (exact tiling)")); } }
        // take everything the current best block gives (usually well below a second)
        loop {
            let n = best.0 + 1;
            let fit = ((l / (blocks[0].w / blocks[0].k as f32)) as usize).min(n_max);
            let n = n.max(fit);
            if n > fit || now() >= time || n * per_set > MAX_GLOBAL { break; }
            match go(&blocks, n, seed + round * 7 + n as u64, at((now() + time * 0.15).min(time)), best.0)? {
                Some(p) => { offer(inst, &p); best = (n, p); note(format!("n={n}")); }
                None => { note(format!("tile n={n} failed")); if best.0 + 1 < n { if let Some(p) = go(&blocks, n - 1, seed, at((now() + time * 0.15).min(time)), best.0)? { offer(inst, &p); best = (n - 1, p); note(format!("n={}", n - 1)); } } break; }
            }
        }
        let left = time - now();
        if best.0 >= n_max || left < 1.0 { break; }
        let gap = (best.0 + 1) as f64 * inst.set_area / (inst.l * inst.wr) * 100.0 - blocks[0].density(inst) * 100.0;
        // n+1 is within reach of the whole-fabric search, or this is the last chance for it
        if best.0 > 0 && std::env::var("NOGLOB").is_err() && (best.0 + 1) * per_set <= MAX_GLOBAL && gap < gap_try && (round >= 1 || gap < gap_try / 2.0) {
            let chunk = if left < time * 0.35 { left } else { time * 0.22 };
            note(format!("global n={} gap {gap:.2}", best.0 + 1));
            if let Some(p) = go(&blocks, best.0 + 1, seed * 77 + round, at(now() + chunk), best.0)? { offer(inst, &p); best = (best.0 + 1, p); note(format!("n={} (global)", best.0)); continue; }
            if time - now() < 1.0 { break; }
        }
        }
        // keep improving the most promising blocks
        round += 1;
        // the last round leaves time for the end stage when one more set is within reach
        let room = (l / ((best.0 + 1) as f32 * blocks[0].w / blocks[0].k as f32) - 1.0) * 100.0;
        // STOPAT=.6 STOPGAP=.5: from this share of the time on, give up when the best block misses more than this (% of the fabric) for one more set
        if arena.is_some() && best.0 > 0 && now() > time * stop.0 && room < -stop.1 { note(format!("stopped, room {room:.2}% for n={}", best.0 + 1)); break; }
        let keep = if room > sp2 { tend } else { 0.15 };
        let last = if best.0 < n_max && room > sp2 - 0.3 && now() < time * (0.95 - keep) { time * (1.0 - keep) } else { time * 0.97 };
        let t2 = at(if arena.is_none() { (now() + time * 0.16).min(time - 0.3) } else if last - now() > time * 0.12 { now() + time * 0.08 } else { last });
        if let (Some(_), true) = (&arena, now() > time * 0.96) { break; }
        if let Some(a) = &arena { a.advance(th, t2); blocks = a.blocks(); if let Ok(f) = std::env::var("SAVEBLK") { ends::save_blocks(&f, &blocks); if has("--saveall") { ends::save_blocks(&format!("{f}.{round}"), &blocks); } } note(format!("round{round} {} ({}{})", show(&blocks), a.stats(), if block::on("LEARN", false) { format!(" shares {}", block::shares()) } else { String::new() })); continue; }
        let top = blocks.len().min(std::env::var("TOP").ok().and_then(|v| v.parse().ok()).unwrap_or((th / 2).max(1))); // TOP=1: every refining thread works on the best block
        let fresh = std::env::var("FRESH").ok().and_then(|v| v.parse().ok()).unwrap_or(th / 4);
        // a failed or crashed refinement only loses its own result, never the run
        let more = par(th, |i| std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| {
            let sd = round * 100 + i as u64;
            if i >= th - fresh { with_cmp(t2, &|dl| solve_block(inst, kmin + (i + round as usize) % 2, seed * 3000 + sd, dl, 0.0, None, 0.85)) }
            else if hop { block::refine_hop(inst, &blocks[i % top], seed * 2000 + sd, t2) }
            else if loose { with_cmp(t2, &|dl| block::refine_loose(inst, &blocks[i % top], seed * 2000 + sd, dl)) }
            else { with_cmp(t2, &|dl| solve_block(inst, blocks[i % top].k, seed * 2000 + sd, dl, 0.0, Some(&blocks[i % top]), 0.7)) }.ok()
        })).ok().flatten());
        blocks.extend(more.into_iter().flatten());
        rank(&mut blocks);
        note(format!("round{round} {}", show(&blocks)));
    }
    // EXT=60: the time is over but the best block has room for one more set: go on with the fabric ends of that block for so many seconds
    let ext = envf("EXT", 0.0);
    if ext > 0.0 && ends && pooled && best.0 > 0 && !blocks.is_empty() && compact::is_sym(inst, &blocks[0]) {
        let dl = Instant::now() + Duration::from_secs_f32(ext);
        while best.0 < n_max && (best.0 + 1) * per_set <= MAX_GLOBAL {
            let n = best.0 + 1;
            let spare = (l / (n as f32 * blocks[0].w / blocks[0].k as f32) - 1.0) * 100.0;
            if spare < envf("EXTGAP", 0.0) || Instant::now() + Duration::from_secs(1) > dl { break; }
            note(format!("longer ends n={n} spare {spare:.2}%"));
            let r = ends::caps_pool(inst, &blocks, n, th, seed * 77 + 5000 + n as u64, dl, false, &mut pool)?;
            if pool.sets() == n { note(format!("{:.0} mm too long", pool.length() - l)); }
            match r { Some(p) => { offer(inst, &p); best = (n, p); note(format!("n={n} (longer ends)")); } None => break }
        }
    }
    if best.0 == 0 { best = lbf_max(inst, seed)?; note("fallback".into()); }
    Ok(best)
}
