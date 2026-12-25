mod block;
mod compact;
mod endlp;
mod ends;
mod global;
mod lp;
mod lp2;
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
    #[cfg(feature = "simd")]
    if a.iter().any(|x| x == "--fast") { sparrow::eval::fast::ON.store(true, std::sync::atomic::Ordering::Relaxed); }
    if a.iter().any(|x| x == "--quick") {
        sparrow::sample::QUICK.store(true, std::sync::atomic::Ordering::Relaxed);
    }
    if a.iter().any(|x| x == "--opt") {
        sparrow::sample::OPT.store(true, std::sync::atomic::Ordering::Relaxed);
    }
    let inst = Inst::load(&a[1])?;
    #[cfg(feature = "simd")]
    if sparrow::sample::opt()
        && sparrow::eval::fast::ON.load(std::sync::atomic::Ordering::Relaxed)
        && !inst.rots.is_empty()
        && inst.rots.iter().all(|&deg| sparrow::eval::nfp45::turned8(deg.to_radians()).is_some())
        && std::env::var("NFP45").map_or(true, |v| v != "0")
    {
        let shapes: Vec<_> = inst.items.iter().map(|i| i.shape_cd().as_ref()).collect();
        let default_cells = if shapes.len() <= 10 { 4096.0 } else if shapes.len() <= 14 { 2048.0 } else { 1024.0 };
        let cells: f64 = std::env::var("NFP45_CELLS").ok().and_then(|v| v.parse().ok()).unwrap_or(default_cells);
        if let Some(tab) = sparrow::eval::nfp45::Tables::new(&shapes, cells) {
            let _ = sparrow::eval::nfp45::TAB.set(tab);
        }
    }
    // Mix cheaper, minimum-bbox 4-angle starts with full-grid starts. Never widen
    // the input's rotation set, even for a temporary search instance.
    let explicit_coarse = a.iter().any(|x| x == "--coarse");
    let use_smart_coarse = !explicit_coarse && sparrow::sample::opt() && !inst.rots.is_empty();
    let ca = get("--coarse", if sparrow::sample::quick() || use_smart_coarse { "0,90,180,270" } else { "" });
    let mut angles = ca.split(',').filter(|x| !x.is_empty()).map(str::parse::<f64>).collect::<Result<Vec<_>, _>>()?;
    if !inst.rots.is_empty() {
        angles.retain(|a| inst.rots.iter().any(|&r| r as f64 == *a));
    }
    let coarse = if use_smart_coarse {
        Inst::load_smart_coarse(&a[1], &inst, None)?
            .or_else(|| {
                if angles.is_empty() || angles.len() >= inst.rots.len() { None }
                else {
                    Inst::load_rot(&a[1], Some(angles.clone())).ok()
                        .filter(|s| !a.iter().any(|x| x == "--sym") || s.half_turn())
                }
            })
    } else if angles.is_empty() || angles.len() >= inst.rots.len() && !inst.rots.is_empty() {
        None
    } else {
        let search = Inst::load_rot(&a[1], Some(angles.clone()))?;
        // Symmetric starts require both members of every half-turn pair.
        (!a.iter().any(|x| x == "--sym") || search.half_turn()).then_some(search)
    };
    let time: f32 = get("--time", "110").parse()?;
    let th: usize = get("--threads", "8").parse()?;
    let seed: u64 = get("--seed", "1").parse()?;
    let mode = get("--mode", "periodic");
    let at = |s: f32| t0 + Duration::from_secs_f32(s);
    let end = at(time);
    let ub = inst.l * inst.w / inst.set_area;
    let mut log = String::new();
    let mut note = |s: String| {
        log += &format!("{:.1}s {s}; ", t0.elapsed().as_secs_f32());
        if sparrow::sample::quick() || sparrow::sample::opt() { PROGRESS.lock().unwrap().clone_from(&log); }
    };

    // safety net first; a watchdog writes the best layout found so far if the search overruns or dies
    let out = get("--out", "out.json");
    let net = inst.shelves();
    let (nb, jb) = inst.export(&net);
    std::fs::write(&out, &jb)?;
    *BEST.lock().unwrap() = (nb, jb);
    if mode == "periodic" {
        // Reserve time to serialize the last verified result if a large
        // whole-sheet LP is still running when the timer expires.
        let limit = if sparrow::sample::quick() || sparrow::sample::opt() { (time - 0.25).max(0.0) } else { time + 1.5 };
        let (o, f, hard) = (out.clone(), a[1].clone(), at(limit));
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
        "accept" => { // dev: how far the walk may drift from the best block (--blocks file), `--hop` seconds each
            let bs = ends::load_blocks(&get("--blocks", ""))?; let (nb, s): (usize, f32) = (get("--nb", "2").parse()?, get("--hop", "40").parse()?);
            let d = block::Hop::default();
            let v = [d, d, block::Hop { temp: 0.005, ..d }, block::Hop { grow: 1.0, back: 0.02, ..d }, block::Hop { temp: 0.0005, ..d }, block::Hop { grow: 1.0, back: 0.0, tmax: 0.006, ..d }];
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
                    let j = serde_json::json!({"w": b.w, "k": k, "W": inst.w, "set_area": inst.set_area, "free": inst.rots.is_empty(), "polys": inst.shapes(&b.pls).iter().map(|s| &s.1).collect::<Vec<_>>()});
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
                let pc = if coarse.is_some() { Some(Inst::load_part(&a[1], Some(angles.clone()), Some(r.clone()))?) } else { None };
                let (n, p) = periodic(&part, pc.as_ref(), th, seed, t0, time, &mut note)?;
                offer(&part, &p);
                (n, vec![])
            } else { periodic(&inst, coarse.as_ref(), th, seed, t0, time, &mut note)? }
        }
        m => anyhow::bail!("unknown mode {m}"),
    };
    offer(&inst, &pls);
    // Keep BEST available until the write is complete, including if the
    // watchdog fires during finalization.
    let best = BEST.lock().unwrap();
    let nv = best.0;
    std::fs::write(&out, &best.1)?;
    println!("{}", serde_json::json!({"file": a[1].rsplit(['/', '\\']).next(), "mode": mode, "seed": seed, "n_search": n.max(nv), "n": nv, "ub": ub, "util": nv as f64 / ub, "sec": t0.elapsed().as_secs_f32(), "log": log}));
    sparrow::prof::show();
    std::process::exit(0); // do not wait for the watchdog
}

// Keep the latest completed round available to the watchdog.
static PROGRESS: std::sync::Mutex<String> = std::sync::Mutex::new(String::new());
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
    // A panic may have originated in the owner of this mutex.
    let result = if why == "panic" { BEST.try_lock().ok() } else { BEST.lock().ok() };
    if let Some(b) = result {
        let _ = std::fs::write(out, &b.1);
        let progress = PROGRESS.try_lock().map(|log| log.clone()).unwrap_or_default();
        println!("{}", serde_json::json!({"progress": progress, "file": file.rsplit(['/', '\\']).next(), "mode": "periodic", "n_search": b.0, "n": b.0, "ub": ub, "util": b.0 as f64 / ub, "sec": t0.elapsed().as_secs_f32(), "log": why}));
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
fn periodic(inst: &Inst, coarse: Option<&Inst>, th: usize, seed: u64, t0: Instant, time: f32, note: &mut dyn FnMut(String)) -> anyhow::Result<(usize, Vec<Pl>)> {
    let opt_adaptive = sparrow::sample::opt() && !inst.rots.is_empty() && time >= 60.0 && inst.half_turn()
        && ["--race", "--sym", "--ends"].iter().all(|flag| std::env::args().any(|a| a == *flag));
    if opt_adaptive {
        return periodic_opt_adaptive(inst, coarse, th, seed, t0, time, note);
    }
    // Independent starts escape different local optima. Carry the first
    // verified layout forward so the second round only attempts more sets.
    let restart = sparrow::sample::quick() && !inst.rots.is_empty() && time >= 80.0 && inst.half_turn()
        && ["--race", "--sym", "--ends"].iter().all(|flag| std::env::args().any(|a| a == *flag));
    let budget = if restart { time * 0.54 } else { time };
    let first = periodic_round(inst, coarse, th, seed, t0, budget, note, None)?;
    let remaining = time - t0.elapsed().as_secs_f32();
    if !restart || remaining < 8.0 || first.0 >= inst.cap { return Ok(first); }
    note(format!("restart after n={}", first.0));
    periodic_round(inst, coarse, th, seed.wrapping_add(1), Instant::now(), remaining, note, Some(first))
}

/// Stagnation-driven adaptive multi-wave search for `--opt` (both discrete `--rot45` and free rotation).
/// Each wave runs an independent Arena; climbing waves keep running up to their cap, while
/// stalled waves restart early into fresh k2/k4 basins instead of idling on saturated plateaus.
/// All waves feed a persistent Hall-of-Fame and cut-length-aware ends pool.
fn periodic_opt_adaptive(inst: &Inst, coarse: Option<&Inst>, th: usize, seed: u64, t0: Instant, time: f32,
                         note: &mut dyn FnMut(String)) -> anyhow::Result<(usize, Vec<Pl>)> {
    let at = |s: f32| t0 + Duration::from_secs_f32(s);
    let now = || t0.elapsed().as_secs_f32();
    let per_set = inst.pieces.iter().map(|p| p.qty).sum::<usize>();
    let set_w = (inst.set_area / inst.w) as f32;
    let kmin = ((inst.min_w / (set_w * 1.12)).ceil() as usize).max(1);
    if kmin * per_set > 160 { note("pieces too small for blocks".into()); return Ok((0, vec![])); }
    let l = inst.inner_l();
    let n_max = ((inst.l * inst.w / inst.set_area) as usize).min(inst.cap);
    if n_max == 0 { return Ok((0, vec![])); }
    const MAX_GLOBAL: usize = 2500;
    let free = inst.rots.is_empty();
    let k2 = 2 * kmin.div_ceil(2);
    let envf = |k: &str, d: f32| std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d);
    let tend = envf("TEND", 0.20);
    let sp1 = envf("SP1", if free { 0.65 } else { 0.55 });
    let sp2 = envf("SP2", -0.35);
    let stale_lim = std::env::var("STALE").ok().and_then(|v| v.parse().ok()).unwrap_or(if free { 5u32 } else { 4u32 });
    // In free rotation k2 dominates on most files (only small sets benefit from dedicated k4 waves);
    // in discrete rotation k4 frequently unlocks denser basins up to ~96 pieces.
    let k4_viable = (k2 + 2) * per_set <= if free { 60 } else { 96 };
    let ends_at = time * (1.0 - tend);
    let hard_end = (time - 0.85).max(time * 0.96);

    let show = |b: &[Block]| b.iter().take(3).map(|b| format!("k{} {:.2}%", b.k, b.density(inst) * 100.0)).collect::<Vec<_>>().join(", ");
    let merge_hof = |hof: &mut Vec<Block>, incoming: &[Block]| {
        for b in incoming {
            if hof.iter().all(|o| o.k != b.k || (o.w - b.w).abs() > 1e-2) {
                hof.push(b.clone());
            }
        }
        hof.sort_by(|x, y| y.density(inst).total_cmp(&x.density(inst)));
        let mut kept: Vec<Block> = hof.iter().take(12).cloned().collect();
        for b in hof.iter().skip(12) {
            if kept.iter().filter(|o| o.k == b.k).count() < 4 { kept.push(b.clone()); }
        }
        kept.sort_by(|x, y| y.density(inst).total_cmp(&x.density(inst)));
        kept.truncate(16);
        *hof = kept;
    };

    let mut best: (usize, Vec<Pl>) = (0, vec![]);
    let mut hof: Vec<Block> = vec![];
    let mut pool = ends::Pool::default();
    let mut round = 0u64;
    let mut last_ends: (usize, f32) = (0, f32::MAX);

    let try_quick = |blocks: &[Block], best: &mut (usize, Vec<Pl>), round: u64, note: &mut dyn FnMut(String)| -> anyhow::Result<()> {
        for b in blocks.iter().take(3) {
            let p = tile_exact(inst, b);
            if p.len() >= (best.0 + 1) * per_set {
                let n = offer(inst, &p);
                if n > best.0 { *best = (n, p); note(format!("n={n} (exact tiling)")); }
            }
            if best.0 < n_max {
                let need_w = l / ((best.0 + 1) as f32 / b.k as f32);
                if b.w < need_w * 1.012 {
                    let be = compact::compact_exact(inst, b, Instant::now() + Duration::from_millis(250));
                    let pe = tile_exact(inst, &be);
                    if pe.len() >= (best.0 + 1) * per_set {
                        let n = offer(inst, &pe);
                        if n > best.0 { *best = (n, pe); note(format!("n={n} (exact compact)")); }
                    }
                }
            }
        }
        if blocks.is_empty() { return Ok(()); }
        let mut miss = usize::MAX;
        loop {
            let fit = ((l / (blocks[0].w / blocks[0].k as f32)) as usize).min(n_max);
            let n = (best.0 + 1).max(fit.min(miss - 1));
            if n > fit || n >= miss || now() >= hard_end || n * per_set > MAX_GLOBAL { break; }
            let room = (l / (n as f32 * blocks[0].w / blocks[0].k as f32) - 1.0) * 100.0;
            if n == best.0 + 1 && best.0 > 0 && room < 2.0 { break; }
            let b0 = &blocks[0];
            let base = if n % b0.k != 0 {
                blocks.iter().filter(|o| o.k != b0.k)
                    .find_map(|o| (1..=n / o.k).find(|&m| (n - m * o.k) % b0.k == 0).map(|m| tile(inst, &[(b0, (n - m * o.k) / b0.k), (o, m)])))
                    .unwrap_or_else(|| tile(inst, &[(b0, n / b0.k)]))
            } else { tile(inst, &[(b0, n / b0.k)]) };
            let fresh: Vec<Pl> = (base.len() / per_set..n).flat_map(|j| extra_set(inst, seed + round * 7 + n as u64 + j as u64)).collect();
            match attempt(inst, n, &base, &fresh, th, seed + round * 7 + n as u64, at((now() + time * 0.025).min(hard_end)), Disrupt::Swap)? {
                Some(p) => {
                    let got = offer(inst, &p);
                    if got >= n {
                        *best = (got, p); note(format!("n={got}"));
                    } else if let Some(q) = compact::resolve(inst, &p, &|| now() >= hard_end) {
                        let got2 = offer(inst, &q);
                        if got2 > best.0 { *best = (got2, q); note(format!("n={got2}")); } else { miss = n; }
                    } else {
                        if got > best.0 { *best = (got, p); }
                        miss = n;
                    }
                }
                None => miss = n,
            }
        }
        Ok(())
    };

    let try_ends = |hof: &[Block], best: &mut (usize, Vec<Pl>), pool: &mut ends::Pool, last_ends: &mut (usize, f32),
                        round: u64, dl: Instant, final_turn: bool, note: &mut dyn FnMut(String)| -> anyhow::Result<bool> {
        if best.0 == 0 || best.0 >= n_max || hof.is_empty() { return Ok(false); }
        let n = best.0 + 1;
        if n * per_set > MAX_GLOBAL { return Ok(false); }
        let sw = hof[0].w / hof[0].k as f32;
        let spare = (l / (n as f32 * sw) - 1.0) * 100.0;
        let trigger = if final_turn {
            spare > sp2
        } else {
            spare > sp1 && (n != last_ends.0 || sw < last_ends.1 * 0.9985)
        };
        if !trigger { return Ok(false); }
        *last_ends = (n, sw);
        note(format!("ends n={n} spare {spare:.2}%"));
        let far = pool.sets() == n && pool.length() - l > 60.0;
        let res = if far {
            let starts = pool.pressed(inst, th);
            if !starts.is_empty() {
                let jobs: Vec<_> = (0..th).map(|i| (starts[i % starts.len()].clone(), vec![])).collect();
                attempt_par(inst, n, &jobs, seed * 77 + round, dl)
            } else { None }
        } else {
            ends::caps_pool(inst, hof, n, th, seed * 77 + round, dl, std::env::var("CMPLOG").is_ok(), pool)?
        };
        if pool.sets() == n { note(format!("{:.0} mm too long", pool.length() - l)); }
        if let Some(p) = res {
            let got = offer(inst, &p);
            if got >= n {
                *best = (got, p);
                note(format!("n={got} (ends)"));
                return Ok(true);
            } else if let Some(q) = compact::resolve(inst, &p, &|| Instant::now() >= dl) {
                let got2 = offer(inst, &q);
                if got2 > best.0 {
                    *best = (got2, q);
                    note(format!("n={got2} (ends)"));
                    return Ok(true);
                }
            }
        }
        Ok(false)
    };

    let mut wave = 0usize;
    while best.0 < n_max && now() < hard_end - 1.4 {
        let cur_room = hof.first().map_or(-99.0, |b| (l / ((best.0 + 1) as f32 * b.w / b.k as f32) - 1.0) * 100.0);
        // Reserve the final `tend` window for uninterrupted `ends` whenever n+1 is within reach.
        if now() >= ends_at - 1.2 && best.0 > 0 && cur_room > sp2 && (best.0 + 1) * per_set <= MAX_GLOBAL {
            let won = try_ends(&hof, &mut best, &mut pool, &mut last_ends, round, at(hard_end), true, note)?;
            if won { continue; }
            break;
        }
        let target_end = if cur_room > sp2 - 0.35 && now() < ends_at - 1.2 { ends_at } else { hard_end };
        let rem = target_end - now();
        if rem < 15.0 {
            // Too little time for a full new wave's stage1; polish the global top block(s) until target_end.
            if hof.is_empty() { break; }
            let slice_end = (now() + 7.5).min(target_end);
            if slice_end - now() < 1.15 {
                if target_end < hard_end - 0.5 && cur_room > sp2 {
                    let won = try_ends(&hof, &mut best, &mut pool, &mut last_ends, round, at(hard_end), true, note)?;
                    if won { continue; }
                }
                break;
            }
            round += 1;
            let mut h = block::Hop { tr1: if free { 0.1 } else { 0.08 }, lazy: 0.0, ltol: 0.01, grow: 2.0, tmax: 0.008, ..block::Hop::default() };
            h.sym = true;
            let lead = hof[0].clone();
            let doubled = (2 * lead.k * per_set <= if free { 72 } else { 96 }
                && hof.iter().all(|b| b.k != 2 * lead.k || b.density(inst) < lead.density(inst)))
                .then(|| block::double(&lead));
            let alt = hof.iter().skip(1).find(|b| b.density(inst) + 0.012 > lead.density(inst)).cloned();
            let dl = at(slice_end);
            let out: Vec<Block> = par(th, |i| {
                let src = if i % 2 == 1 {
                    if let Some(ref d) = doubled && round % 2 == 1 { d }
                    else if let Some(ref a) = alt { a }
                    else { &lead }
                } else { &lead };
                block::hop_with(inst, src, seed * 9001 + round * 13 + i as u64, dl, h).unwrap_or_else(|_| src.clone())
            });
            merge_hof(&mut hof, &out);
            try_quick(&hof, &mut best, round, note)?;
            note(format!("polish{round} {}", show(&hof)));
            if try_ends(&hof, &mut best, &mut pool, &mut last_ends, round, at((now() + 7.5).min(hard_end)), false, note)? {
                continue;
            }
            continue;
        }

        // Launch a brand-new independent wave (fresh RNG seed, fresh Arena).
        #[cfg(feature = "simd")]
        let fast_nfp = sparrow::eval::nfp45::TAB.get().is_some();
        #[cfg(not(feature = "simd"))]
        let fast_nfp = false;
        let p0 = if free { 2.00f32 } else if fast_nfp { 0.88f32 } else { 1.25f32 };
        let s1_0 = if free { (time * 0.23).clamp(11.0, 26.0) } else { (time * 0.20).clamp(10.0, 22.5) };
        let (ks, probe, s1_len, wave_cap) = if k4_viable {
            match wave {
                0 => (
                    if free { vec![(k2, true), (k2, true), (k2 + 2, true), (k2, true)] } else { vec![(k2, true)] },
                    p0,
                    s1_0,
                    (time * if free { 0.56 } else { 0.46 }).min(rem),
                ),
                1 => (
                    vec![(k2 + 2, true)],
                    if free { 2.0f32 } else if fast_nfp { 1.10f32 } else { 1.50f32 },
                    (rem * 0.34).clamp(9.0, 17.5),
                    (time * 0.42).min(rem),
                ),
                w => {
                    let use_k4 = w % 2 == 1;
                    if use_k4 {
                        (vec![(k2 + 2, true)], if free { 1.80f32 } else if fast_nfp { 1.00f32 } else { 1.35f32 }, (rem * 0.32).clamp(7.5, 14.5), rem)
                    } else {
                        (vec![(k2, true)], if free { 1.50f32 } else { p0 }, (rem * 0.30).clamp(6.5, 13.0), rem)
                    }
                }
            }
        } else {
            match wave {
                0 => (
                    vec![(k2, true)],
                    p0,
                    s1_0,
                    (time * if free { 0.58 } else { 0.48 }).min(rem),
                ),
                1 => (
                    vec![(k2, true)],
                    if free { 1.60f32 } else { p0 },
                    (rem * 0.34).clamp(8.5, 16.5),
                    (time * 0.42).min(rem),
                ),
                _ => (
                    vec![(k2, true)],
                    if free { 1.40f32 } else { p0 },
                    (rem * 0.30).clamp(6.5, 13.0),
                    rem,
                ),
            }
        };
        let w_start = now();
        let w_cap_end = (w_start + wave_cap).min(target_end);
        let s1_end = at(w_start + s1_len);
        let hop_at = s1_end;
        let arena = block::Arena::new(inst, coarse, ks.clone(), seed.wrapping_add(wave as u64), probe, hop_at, at(w_cap_end), th);
        arena.advance(th, s1_end);
        let wb = arena.blocks();
        let hof_before = hof.first().map(|b| (b.k, b.density(inst)));
        if !wb.is_empty() {
            merge_hof(&mut hof, &wb);
            if wave == 0 {
                note(format!("stage1 {}", show(&wb)));
            } else {
                note(format!("wave{wave} s1 {} | hof {}", show(&wb), show(&hof)));
            }
            try_quick(&hof, &mut best, round, note)?;
        }
        // Skip hopping a late same-k wave whose stage-1 fell far below the HoF leader;
        // polish the HoF leader (and its doubled copy) instead of burning 25s on a weak basin.
        let mut wave_best = wb.first().map_or(0.0, |b| b.density(inst));
        let skip_weak = wave >= 1
            && hof_before.is_some_and(|(hk, hd)| wb.first().is_none_or(|b| b.k == hk && b.density(inst) + 0.014 < hd));
        if skip_weak && !hof.is_empty() {
            let p_end = (now() + 10.0).min(w_cap_end);
            if p_end - now() >= 2.0 {
                round += 1;
                let mut h = block::Hop { tr1: if free { 0.1 } else { 0.08 }, lazy: 0.0, ltol: 0.01, grow: 2.0, tmax: 0.008, ..block::Hop::default() };
                h.sym = true;
                let lead = hof[0].clone();
                let doubled = (2 * lead.k * per_set <= if free { 72 } else { 96 }
                    && hof.iter().all(|b| b.k != 2 * lead.k || b.density(inst) < lead.density(inst)))
                    .then(|| block::double(&lead));
                let alt = hof.iter().skip(1).find(|b| b.density(inst) + 0.012 > lead.density(inst)).cloned();
                let dl = at(p_end);
                let out: Vec<Block> = par(th, |i| {
                    let src = if i % 2 == 1 {
                        if let Some(ref d) = doubled { d }
                        else if let Some(ref a) = alt { a }
                        else { &lead }
                    } else { &lead };
                    block::hop_with(inst, src, seed * 8009 + round * 17 + i as u64, dl, h).unwrap_or_else(|_| src.clone())
                });
                merge_hof(&mut hof, &out);
                try_quick(&hof, &mut best, round, note)?;
                note(format!("polish{round} {} (skip weak wave{wave})", show(&hof)));
                let _ = try_ends(&hof, &mut best, &mut pool, &mut last_ends, round, at((now() + 7.5).min(hard_end)), false, note)?;
            }
            wave += 1;
            continue;
        }
        let mut stale = 0u32;
        let mut hop_rounds = 0u32;
        let mut prev_hops = arena.hops();
        while best.0 < n_max {
            let room = hof.first().map_or(-99.0, |b| (l / ((best.0 + 1) as f32 * b.w / b.k as f32) - 1.0) * 100.0);
            let soft_end = if room > sp2 - 0.35 && now() < ends_at - 1.2 {
                w_cap_end.min(ends_at)
            } else if room > sp2 && now() >= ends_at - 1.2 {
                break;
            } else {
                (w_start + wave_cap).min(hard_end)
            };
            if try_ends(&hof, &mut best, &mut pool, &mut last_ends, round, at((now() + 7.5).min(hard_end)), false, note)? {
                continue;
            }
            let step_end = (now() + if free { 5.2 } else { 4.2 }).min(soft_end);
            if step_end - now() < 1.15 { break; }
            round += 1;
            arena.advance(th, at(step_end));
            let cur_hops = arena.hops();
            let did_hop = cur_hops > prev_hops;
            prev_hops = cur_hops;
            if did_hop { hop_rounds += 1; }
            let wb2 = arena.blocks();
            if !wb2.is_empty() {
                let d0 = wb2[0].density(inst);
                if d0 > wave_best + 2e-4 {
                    wave_best = d0;
                    stale = 0;
                } else if did_hop {
                    stale += 1;
                }
                merge_hof(&mut hof, &wb2);
                try_quick(&hof, &mut best, round, note)?;
                note(format!("round{round} {} ({})", show(&hof), arena.stats()));
            } else if did_hop {
                stale += 1;
            }
            // Adaptive early restart: once a wave stalls for `stale_lim` actual hop rounds (~16s),
            // launch a fresh wave immediately if enough time remains before `ends_at` (or `hard_end`).
            let next_target = if hof.first().map_or(-99.0, |b| (l / ((best.0 + 1) as f32 * b.w / b.k as f32) - 1.0) * 100.0) > sp2 - 0.35 {
                ends_at
            } else {
                hard_end
            };
            if hop_rounds >= stale_lim && stale >= stale_lim && next_target - now() >= 18.0 {
                note(format!("wave{wave} restart (stale {stale})"));
                break;
            }
        }
        wave += 1;
    }

    if best.0 == 0 { best = lbf_max(inst, seed)?; note("fallback".into()); }
    Ok(best)
}

fn periodic_round(inst: &Inst, coarse: Option<&Inst>, th: usize, seed: u64, t0: Instant, time: f32,
                  note: &mut dyn FnMut(String), incumbent: Option<(usize, Vec<Pl>)>) -> anyhow::Result<(usize, Vec<Pl>)> {
    let at = |s: f32| t0 + Duration::from_secs_f32(s);
    let now = || t0.elapsed().as_secs_f32();
    let per_set = inst.pieces.iter().map(|p| p.qty).sum::<usize>();
    let set_w = (inst.set_area / inst.w) as f32; // length of one set at 100 %
    let kmin = ((inst.min_w / (set_w * 1.12)).ceil() as usize).max(1);
    if kmin * per_set > 160 { note("pieces too small for blocks".into()); return Ok((0, vec![])); }
    let l = inst.inner_l();
    let n_max = ((inst.l * inst.w / inst.set_area) as usize).min(inst.cap);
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
    // Larger blocks are more expensive to refine. Probe more starts
    // at the smallest usable even period before promoting the leaders.
    let opt_45 = sparrow::sample::opt() && !inst.rots.is_empty() && sym && has("--race");
    let short = (sparrow::sample::quick() || opt_45) && sym && has("--race");
    let (probe, hop_at) = if incumbent.is_some() { (1.5, 0.32) }
        else if short { (0.65, 0.34) }
        else if has("--fast") { (2.0, 0.3) }
        else { (4.0, 0.3) };
    let ks: Vec<(usize, bool)> = if sym {
        let k = 2 * kmin.div_ceil(2);
        // sets per block of successive starts, on top of the smallest even number (KS=0,0,2,0)
        std::env::var("KS").map(|v| v.split(',').map(|x| (k + x.parse::<usize>().unwrap(), true)).collect())
            .unwrap_or_else(|_| {
                if !short || incumbent.is_some() { vec![(k, true), (k, true), (k + 2, true), (k, true)] }
                else { vec![(k, true)] }
            })
    } else { vec![(kmin, false), (kmin + 1, false)] };
    let arena = has("--race").then(|| block::Arena::new(inst, coarse, ks, seed,
        std::env::var("PROBE").ok().and_then(|v| v.parse().ok()).unwrap_or(probe),
        at(time * std::env::var("HOPAT").ok().and_then(|v| v.parse().ok()).unwrap_or(hop_at)),
        at(time), th));
    let mut blocks: Vec<Block> = if let Some(a) = &arena {
        a.advance(th, at(t1));
        a.blocks()
    } else { par(th, |i| (0..2u64).filter_map(|r| {
        let k = kmin + (i + r as usize) % 2;
        let k = if sym && !(has("--semi") && (i + r as usize) % 2 == 0) { 2 * ((k + 1) / 2).max(1) } else { k };
        let search = if r == 0 || inst.rots.is_empty() { coarse.unwrap_or(inst) } else { inst };
        with_cmp(at(t1 * (r + 1) as f32 / 2.0), &|dl| solve_block_sym(search, k, seed * 1000 + i as u64 * 10 + r, dl, 0.0, None, 0.85, sym)).ok()
    }).collect::<Vec<_>>()).into_iter().flatten().collect() };
    let rank = |b: &mut Vec<Block>| { b.sort_by(|x, y| y.density(inst).total_cmp(&x.density(inst))); b.truncate(24); };
    let show = |b: &[Block]| b.iter().take(3).map(|b| format!("k{} {:.2}%", b.k, b.density(inst) * 100.0)).collect::<Vec<_>>().join(", ");
    rank(&mut blocks);
    if blocks.is_empty() { return Ok(incumbent.unwrap_or_default()); }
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
    let mut best = incumbent.unwrap_or_default();
    let mut last_ends: (usize, f32) = (0, f32::MAX);
    let mut round = 0u64;
    let mut plans: (usize, Vec<ends::Plan>) = (0, vec![]);
    let mut pool = ends::Pool::default(); // ends of symmetric patterns, kept from round to round
    let mut was_far = false;
    let envf = |k: &str, d: f32| std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d);
    let tend = envf("TEND", 0.22); // share of the time kept for the last end stage
    let pooled = sym && std::env::var("OLDENDS").is_err();
    // spare fabric (%) from which the end stage starts at once / in its last turn; the whole-sheet squeeze gives about 0.25 % back
    let (sp1, sp2) = if pooled {
        let d_sp1 = if sparrow::sample::quick() || opt_45 { 1.2 } else if sparrow::sample::opt() { 0.55 } else { 0.2 };
        let d_sp2 = if opt_45 { -0.35 } else { -0.15 };
        (envf("SP1", d_sp1), envf("SP2", d_sp2))
    } else { (0.2, 0.03) };
    loop {
        if ends { // same order as below, but the N+1 search works on the two fabric ends only
            for b in blocks.iter().take(3) {
                let p = tile_exact(inst, b);
                if p.len() >= (best.0 + 1) * per_set || !(short || opt_45) {
                    let n = offer(inst, &p);
                    if n > best.0 { best = (n, p); note(format!("n={n} (exact tiling)")); }
                }
                if (opt_45 || sparrow::sample::opt()) && best.0 < n_max && time - now() > 2.0 {
                    let need_w = l / ((best.0 + 1) as f32 / b.k as f32);
                    if b.w < need_w * 1.012 {
                        let be = compact::compact_exact(inst, b, Instant::now() + Duration::from_millis(250));
                        let pe = tile_exact(inst, &be);
                        if pe.len() >= (best.0 + 1) * per_set {
                            let n = offer(inst, &pe);
                            if n > best.0 { best = (n, pe); note(format!("n={n} (exact compact)")); }
                        }
                    }
                }
            }
            let mut miss = usize::MAX;
            loop { // quick wins
                let fit = ((l / (blocks[0].w / blocks[0].k as f32)) as usize).min(n_max);
                let n = (best.0 + 1).max(fit.min(miss - 1));
                if n > fit || n >= miss || now() >= time || n * per_set > MAX_GLOBAL { break; }
                // little room: the end stage does this better, and this search would take its time (all of it near the end of the run)
                let room = (l / (n as f32 * blocks[0].w / blocks[0].k as f32) - 1.0) * 100.0;
                if arena.is_some() && n == best.0 + 1 && best.0 > 0 && room < 2.0 { break; }
                match go(&blocks, n, seed + round * 7 + n as u64, at((now() + time * 0.025).min(time)), best.0)? {
                    Some(p) if sparrow::sample::opt() => {
                        let got = offer(inst, &p);
                        if got >= n {
                            best = (got, p); note(format!("n={got}"));
                        } else if let Some(q) = compact::resolve(inst, &p, &|| now() >= time - 1.0) {
                            let got2 = offer(inst, &q);
                            if got2 > best.0 { best = (got2, q); note(format!("n={got2}")); } else { miss = n; }
                        } else {
                            if got > best.0 { best = (got, p); }
                            miss = n;
                        }
                    }
                    Some(p) => { offer(inst, &p); best = (n, p); note(format!("n={n}")); }
                    None => miss = n,
                }
            }
            let left = time - now();
            if best.0 >= n_max || left < 1.0 { break; }
            let n = best.0 + 1;
            let final_turn = left < time * (tend + 0.01);
            let sw = blocks[0].w / blocks[0].k as f32;
            let spare = (l / (n as f32 * sw) - 1.0) * 100.0; // % of the fabric the pattern does not need for n sets
            let fresh_early = !(opt_45 || sparrow::sample::opt()) || n != last_ends.0 || sw < last_ends.1 * 0.999;
            // Right after stage1 (round == 0), avoid burning 20s on a marginal block before even 1 hop round.
            let sp1_eff = if sparrow::sample::opt() && !opt_45 && round == 0 { sp1.max(1.0) } else { sp1 };
            if best.0 > 0 && n * per_set <= MAX_GLOBAL && (if arena.is_some() { (spare > sp1_eff && fresh_early) || (spare > sp2 && final_turn) } else { (spare > 0.3 || left < time * 0.3) && spare > -gap_try as f32 }) {
                last_ends = (n, sw);
                let end_margin = if opt_45 { 0.85 } else if sparrow::sample::opt() { 1.15 } else { 0.35 };
                let end_chunk = if sparrow::sample::opt() && !opt_45 {
                    if final_turn { left } else { (time * 0.17).min(19.0).min(left) }
                } else if left < time * 0.35 {
                    left
                } else {
                    time * 0.2
                };
                let dl = at((now() + end_chunk).min(time - end_margin));
                note(format!("ends n={n} spare {spare:.2}%"));
                // ends that stay far too long (n not a multiple of k, few large pieces): the whole-fabric search gets the next turn
                let far = if pooled { pool.sets() == n && pool.length() - l > 60.0 && !was_far } else { plans.0 == n && !plans.1.is_empty() && plans.1[0].length() - l > 40.0 };
                was_far = far;
                let mut r = if far && opt_45 && pooled {
                    let starts = pool.pressed(inst, th);
                    note(format!("pressed sheet ({} starts, over {:.0} mm)", starts.len(), pool.length() - l));
                    let lp_dl = (Instant::now() + Duration::from_secs_f32(1.5)).min(dl);
                    let resolved = starts.first().and_then(|p| compact::resolve(inst, p, &|| Instant::now() >= lp_dl));
                    if resolved.is_some() {
                        resolved
                    } else if !starts.is_empty() {
                        let jobs: Vec<_> = (0..th).map(|i| (starts[i % starts.len()].clone(), vec![])).collect();
                        attempt_par(inst, n, &jobs, seed * 77 + round, dl)
                    } else {
                        go(&blocks, n, seed * 77 + round, dl, best.0)?
                    }
                } else if far { plans.1.clear(); go(&blocks, n, seed * 77 + round, dl, best.0)? } else if spare > sp2 {
                    if pooled && compact::is_sym(inst, &blocks[0]) {
                        ends::caps_pool(inst, &blocks, n, th, seed * 77 + round, dl, std::env::var("CMPLOG").is_ok(), &mut pool)?
                    } else {
                    if plans.0 != n { plans = (n, vec![]); }
                    ends::caps_more(inst, &blocks, n, th, seed * 77 + round, dl, std::env::var("CMPLOG").is_ok(), &mut plans.1)?.map(|x| x.0) }
                } else { go(&blocks, n, seed * 77 + round, dl, best.0)? };
                if r.is_none() && (opt_45 || sparrow::sample::opt()) && pooled && pool.sets() == n && pool.length() - l > 0.0 && pool.length() - l <= 5.0 && (dl - Instant::now()).as_secs_f32() > 0.5 {
                    if let Some(p) = pool.pressed(inst, 1).into_iter().next() {
                        r = compact::resolve(inst, &p, &|| Instant::now() >= dl);
                    }
                }
                if pooled && pool.sets() == n { note(format!("{:.0} mm too long", pool.length() - l)); }
                if let Some(p) = r {
                    if sparrow::sample::opt() {
                        let got = offer(inst, &p);
                        if got >= n {
                            best = (got, p); note(format!("n={got} (ends)")); continue;
                        } else if let Some(q) = compact::resolve(inst, &p, &|| Instant::now() >= dl) {
                            let got2 = offer(inst, &q);
                            if got2 > best.0 { best = (got2, q); note(format!("n={got2} (ends)")); continue; }
                        }
                    } else {
                        offer(inst, &p); best = (n, p); note(format!("n={n} (ends)")); continue;
                    }
                }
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
        let gap = (best.0 + 1) as f64 * inst.set_area / (inst.l * inst.w) * 100.0 - blocks[0].density(inst) * 100.0;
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
        let keep = if room > sp2 { tend } else { 0.15 };
        let end_cap = if opt_45 || sparrow::sample::opt() { (time - 0.85).max(time * 0.96) } else { time * 0.97 };
        let last = if best.0 < n_max && room > sp2 - 0.3 && now() < time * (0.95 - keep) { time * (1.0 - keep) } else { end_cap };
        let step_step = if opt_45 { (time * 0.08).max(2.0) } else { time * 0.08 };
        let t2 = at(if arena.is_none() { (now() + time * 0.16).min(time - 0.3) } else if last - now() > (time * 0.12).max(step_step) { now() + step_step } else { last });
        if let Some(_) = &arena {
            if opt_45 {
                if last - now() < 1.15 { break; }
            } else if now() > time * 0.96 { break; }
        }
        if let Some(a) = &arena {
            a.advance(th, t2);
            blocks = a.blocks();
            if let Ok(f) = std::env::var("SAVEBLK") { ends::save_blocks(&f, &blocks); if has("--saveall") { ends::save_blocks(&format!("{f}.{round}"), &blocks); } }
            note(format!("round{round} {} ({})", show(&blocks), a.stats()));
            continue;
        }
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
    if best.0 == 0 { best = lbf_max(inst, seed)?; note("fallback".into()); }
    Ok(best)
}
