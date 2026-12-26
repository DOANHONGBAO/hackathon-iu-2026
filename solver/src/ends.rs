//! Fabric ends: the finite fabric cuts the periodic pattern at x = 0 and x = l.
use crate::block::Block;
use crate::global::*;
use crate::inst::{Inst, Pl};
use anyhow::Result;
use jagua_rs::Instant;
use jagua_rs::geometry::DTransformation;
use jagua_rs::probs::spp::entities::{SPPlacement, SPProblem, SPSolution};
use rand::rngs::Xoshiro256PlusPlus;
use rand::{RngExt, SeedableRng};
use sparrow::config::DEFAULT_SPARROW_CONFIG;
use sparrow::optimizer::explore::disrupt_solution;
use sparrow::optimizer::separator::Separator;
use sparrow::util::listener::DummySolListener;
use std::sync::atomic::{AtomicBool, Ordering::Relaxed};
use std::time::Duration;

pub fn save_blocks(f: &str, bs: &[Block]) {
    let j: Vec<_> = bs.iter().map(|b| serde_json::json!({"k": b.k, "w": b.w, "pls": b.pls.iter().map(|(i, d)| (*i, d.rotation(), d.translation().0, d.translation().1)).collect::<Vec<_>>()})).collect();
    let _ = std::fs::write(f, serde_json::json!(j).to_string());
}

/// Blocks as `save_blocks` wrote them (EDGE unchanged)
pub fn load_raw(f: &str) -> Result<Vec<Block>> {
    #[derive(serde::Deserialize)] struct B { k: usize, w: f32, pls: Vec<(usize, f32, f32, f32)> }
    let v: Vec<B> = serde_json::from_str(&std::fs::read_to_string(f)?)?;
    Ok(v.into_iter().map(|b| Block { k: b.k, w: b.w, pls: b.pls.into_iter().map(|(i, r, x, y)| (i, DTransformation::new(r, (x, y)))).collect() }).collect())
}

pub fn load_blocks(f: &str) -> Result<Vec<Block>> {
    #[derive(serde::Deserialize)] struct B { k: usize, w: f32, pls: Vec<(usize, f32, f32, f32)> }
    let v: Vec<B> = serde_json::from_str(&std::fs::read_to_string(f)?)?;
    Ok(v.into_iter().map(|b| Block { k: b.k, w: b.w, pls: b.pls.into_iter().map(|(i, r, x, y)| (i, DTransformation::new(r, (x, y + crate::inst::edge() as f32)))).collect() }).collect())
}

/// Starting layout as in `periodic`
fn start_old(inst: &Inst, blocks: &[Block], n: usize) -> Vec<Pl> {
    let b = &blocks[0];
    if n % b.k != 0 {
        for o in blocks.iter().filter(|o| o.k != b.k) { for m in 1..=n / o.k { if (n - m * o.k) % b.k == 0 { return tile(inst, &[(b, (n - m * o.k) / b.k), (o, m)]); } } }
    }
    tile(inst, &[(b, n / b.k)])
}

/// Dev mode: only the end stage, on saved blocks. The fabric length is set so that the block leaves `margin` % of spare density for n sets.
pub fn dev(file: &str, bf: &str, th: usize, seed: u64, time: f32, method: &str, margins: &str, bi: usize, out: &str) -> Result<()> {
    let mut inst = Inst::load(file)?;
    let mut blocks = load_blocks(bf)?;
    let m = blocks.len(); blocks.rotate_left(bi % m);
    let per_set = inst.pieces.iter().map(|p| p.qty).sum::<usize>();
    let (l0, w0) = (inst.l, blocks[0].w); // the length is that of the block as it was saved
    if let Ok(s) = std::env::var("RECOMP") { // compact the saved blocks again first (they may come from a run with another EDGE)
        for b in blocks.iter_mut() { let c = crate::compact::compact_with(&inst, b, Instant::now() + Duration::from_secs_f32(s.parse()?), crate::compact::Opt { sym: true, ..Default::default() }); eprintln!("RECOMP k{} {:.3} -> {:.3} sym {}", b.k, b.density(&inst) * 100.0, c.density(&inst) * 100.0, crate::compact::is_sym(&inst, &c)); *b = c; }
    }
    if method == "hop" { // dev: block hopping for `time` s from each of the first ten blocks, one thread per block
        let next = std::sync::atomic::AtomicUsize::new(0);
        let r = crate::par(th, |_| { let mut r = vec![]; loop { let i = next.fetch_add(1, Relaxed); if i >= blocks.len().min(10) || !crate::compact::is_sym(&inst, &blocks[i]) { if i >= 10 { break r; } continue; }
            let m = crate::block::hop_with(&inst, &blocks[i], seed * 100 + i as u64, Instant::now() + Duration::from_secs_f32(time), crate::block::Hop::default()).unwrap(); r.push((i, blocks[i].density(&inst) * 100.0, m.density(&inst) * 100.0)); } });
        for (i, a, b) in r.into_iter().flatten() { println!("HOP {} {i} {a:.3} {b:.3}", file.rsplit(['/', '\\']).next().unwrap()); }
        std::process::exit(0);
    }
    { // how much larger the collision shapes are than the outlines with half the gap around them, mm of fabric per set
        let mut e = 0.0; for (it, p) in inst.items.iter().zip(&inst.pieces) { let c = it.shape_cd(); let v = c.vertices(); let per: f32 = (0..p.verts.len()).map(|i| { let (a, b) = (p.verts[i], p.verts[(i + 1) % p.verts.len()]); (a[0] - b[0]).hypot(a[1] - b[1]) as f32 }).sum(); let _ = v; e += p.qty as f32 * (c.area() - crate::inst::area(&p.verts) as f32 - 0.5 * per - 0.785); }
        eprintln!("SHAPES {:.3} mm per set of {:.1}", e / inst.wr as f32, inst.set_area / inst.wr);
    }
    let b = blocks[0].clone();
    for mg in margins.split(',') {
        let mg: f64 = mg.parse()?;
        // number of sets: what the block density promises on the real fabric
        let n = (l0 / (w0 as f64 / b.k as f64)) as usize;
        inst.l = n as f64 * w0 as f64 / b.k as f64 * (1.0 + mg / 100.0);
        let t = Instant::now();
        let dl = t + Duration::from_secs_f32(time);
        let sd = seed * 77;
        let r = match method {
            "old" => {
                let base = start_old(&inst, &blocks, n);
                let fresh: Vec<Pl> = (base.len() / per_set..n).flat_map(|j| extra_set(&inst, sd + j as u64)).collect();
                attempt(&inst, n, &base, &fresh, th, sd, dl, Disrupt::Swap)?
            }
            "both" => { // as in `periodic --ends`
                let base = start_old(&inst, &blocks, n);
                let fresh: Vec<Pl> = (base.len() / per_set..n).flat_map(|j| extra_set(&inst, sd + j as u64)).collect();
                match attempt(&inst, n, &base, &fresh, th, sd, t + (dl - t).mul_f32(0.12), Disrupt::Swap)? { Some(p) => Some(p), None => caps(&inst, &blocks, n, th, sd, dl, true)?.map(|(p, _)| p) }
            }
            "lp" => { // dev: joint compaction of the untouched ends, alone
                let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
                let tr: f64 = std::env::var("TR").ok().and_then(|v| v.parse().ok()).unwrap_or(8.0);
                for (len, x0) in cuts(&inst, &b, n).into_iter().step_by(5).take(3) {
                    let p = plan(&inst, &b, n, len, x0, 1.2 * inst.dmax, &mut rng);
                    let t = Instant::now();
                    let d: Vec<f32> = p.ends.iter().map(|e| crate::endlp::shorten(&inst, &e.pls, e.l, e.f, e.left, tr, 60, &|| false).1).collect();
                    println!("LPTEST {} cost {:.1} gain {d:.1?} -> {:.1} in {:.2}s", p.tag, len - n as f32 * p.sw, len - n as f32 * p.sw - d[0] - d[1], t.elapsed().as_secs_f32());
                }
                continue;
            }
            "pool2" | "caps2" => { // two calls: half of the time on the blocks of BLK1, the rest on the refined blocks
                let first = load_blocks(&std::env::var("BLK1")?)?; let mid = t + (dl - t) / 2;
                if method == "pool2" {
                    let mut p = Pool::default();
                    match caps_pool(&inst, &first, n, th, sd, mid, true, &mut p)? { Some(r) => Some(r), None => { eprintln!("SECOND"); caps_pool(&inst, &blocks, n, th, sd + 1, dl, true, &mut p)? } }
                } else {
                    let mut p = vec![];
                    match caps_more(&inst, &first, n, th, sd, mid, true, &mut p)? { Some(r) => Some(r.0), None => { eprintln!("SECOND"); caps_more(&inst, &blocks, n, th, sd + 1, dl, true, &mut p)?.map(|r| r.0) } }
                }
            }
            "pool" => caps_pool(&inst, &blocks, n, th, sd, dl, true, &mut Pool::default())?,
            "caps" => caps(&inst, &blocks, n, th, sd, dl, true)?.map(|(p, _)| p),
            _ => anyhow::bail!("method"),
        };
        let s = t.elapsed().as_secs_f32();
        let ok = r.is_some();
        let v = r.map(|p| { let e = inst.export(&inst.shapes(&p)); let _ = std::fs::write(out, &e.1); e.0 });
        println!("{}", serde_json::json!({"file": file.rsplit(['/', '\\']).next(), "k": b.k, "dens": b.density(&inst) * 100.0, "n": n, "margin": mg, "l": inst.l, "seed": seed, "method": method, "ok": ok && v == Some(n), "nv": v, "sec": s}));
    }
    std::process::exit(0);
}

/// One end of the fabric: the first `f` pieces are fixed (the periodic pattern begins there), the others may move.
/// The wall is at x = 0 (`left`) or at x = `l`; the other side is open.
#[derive(Clone)]
struct End { pls: Vec<Pl>, f: usize, l: f32, left: bool }

/// A periodic layout cut along the piece outlines, `len` long, with its two ends taken out
pub struct Plan { /** length of one set in the pattern */ sw: f32, mid: Vec<Pl>, ends: [End; 2], l0: [f32; 2], /** shift of the right end */ rx: f32, len: f32, busy: [bool; 2], runs: [usize; 2], /** runs without gain since the last gain */ dry: [usize; 2], /** both ends hold the same pieces */ same: bool, /** the other end got better: try its half turn here */ turn: [bool; 2], tag: String }
impl Plan {
    pub fn length(&self) -> f32 { self.len - (self.l0[0] - self.ends[0].l) - (self.l0[1] - self.ends[1].l) }
    fn layout(&self) -> Vec<Pl> {
        let g = self.l0[0] - self.ends[0].l;
        let e = &self.ends;
        e[0].pls[e[0].f..].iter().copied().chain(self.mid.iter().map(|p| shift(p, -g))).chain(e[1].pls[e[1].f..].iter().map(|p| shift(p, self.rx - g))).collect()
    }
}

struct Term<'a>(Instant, &'a AtomicBool);
impl sparrow::util::terminator::Terminator for Term<'_> {
    fn kill(&self) -> bool { Instant::now() > self.0 || self.1.load(Relaxed) }
    fn new_timeout(&mut self, _: Duration) {}
    fn timeout_at(&self) -> Option<Instant> { Some(self.0) }
}

fn shift(p: &Pl, dx: f32) -> Pl { let (x, y) = p.1.translation(); (p.0, DTransformation::new(p.1.rotation(), (x + dx, y))) }

/// x-extent of a piece
fn ext(inst: &Inst, p: &Pl) -> (f32, f32) {
    let (s, c) = p.1.rotation().sin_cos(); let x = p.1.translation().0;
    inst.items[p.0].shape_cd().vertices().iter().map(|v| v.0 * c - v.1 * s + x).fold((f32::MAX, f32::MIN), |(a, b), x| (a.min(x), b.max(x)))
}

/// Cut the endless pattern along the piece outlines: for every cut position the shortest fabric that holds `n` complete sets.
/// Returns (length, cut) sorted by length.
pub fn cuts(inst: &Inst, b: &Block, n: usize) -> Vec<(f32, f32)> {
    let h = crate::inst::SEP / 2.0 + 0.01;
    let ex: Vec<(f32, f32)> = b.pls.iter().map(|p| ext(inst, p)).collect();
    let mut r: Vec<(f32, f32)> = ex.iter().map(|e| e.0.rem_euclid(b.w)).map(|x0| { // the best cuts touch the left side of a piece
        let mut v: Vec<Vec<f32>> = vec![vec![]; inst.pieces.len()]; // right sides of the copies behind the cut
        for (p, e) in b.pls.iter().zip(&ex) {
            let a = x0 - 1e-3 + (e.0 - x0 + 1e-3).rem_euclid(b.w) + e.1 - e.0;
            for j in 0..=(n / b.k + 2) { v[p.0].push(a + j as f32 * b.w); }
        }
        let x1 = v.iter_mut().zip(&inst.pieces).filter(|(_, p)| p.qty > 0).map(|(v, p)| { v.sort_by(f32::total_cmp); v[p.qty * n - 1] }).fold(f32::MIN, f32::max);
        (x1 - x0 + 2.0 * h, x0)
    }).collect();
    r.sort_by(|a, b| a.0.total_cmp(&b.0));
    r
}

/// `n` sets of the pattern behind the cut `x0`; surplus pieces are taken from the ends. `cap`: depth of an end that will be searched
fn plan(inst: &Inst, b: &Block, n: usize, l: f32, x0: f32, cap: f32, rng: &mut Xoshiro256PlusPlus) -> Plan {
    let h = crate::inst::SEP / 2.0 + 0.01;
    let mut v: Vec<Pl> = vec![];
    for p in &b.pls { for j in -3..=(n / b.k) as i32 + 4 {
        let q = shift(p, j as f32 * b.w - x0 + h);
        let e = ext(inst, &q);
        if e.0 >= h - 2e-3 && e.1 <= l - h + 2e-3 { v.push(q); }
    } }
    let bias = rng.random_range(-0.3..0.3) * b.w;
    for t in 0..inst.pieces.len() {
        let have = v.iter().filter(|p| p.0 == t).count();
        for _ in inst.pieces[t].qty * n..have { // the copy closest to an end leaves
            let i = (0..v.len()).filter(|i| v[*i].0 == t).min_by(|i, j| { let f = |i: usize| { let e = ext(inst, &v[i]); (e.0 + bias).min(l - e.1) }; f(*i).total_cmp(&f(*j)) }).unwrap();
            v.swap_remove(i);
        }
    }
    let cap = cap.min(l * 0.4);
    let (le, z): (Vec<Pl>, Vec<Pl>) = v.into_iter().partition(|p| p.1.translation().0 < cap);
    let (ri, mid): (Vec<Pl>, Vec<Pl>) = z.into_iter().partition(|p| p.1.translation().0 > l - cap);
    let lw = le.iter().map(|p| ext(inst, p).1).fold(0.0, f32::max) + 5.0;
    let rx = ri.iter().map(|p| ext(inst, p).0).fold(l, f32::min) - 5.0;
    let fl: Vec<Pl> = mid.iter().filter(|p| ext(inst, p).0 < lw).copied().collect();
    let fr: Vec<Pl> = mid.iter().filter(|p| ext(inst, p).1 > rx).map(|p| shift(p, -rx)).collect();
    let (nl, nr) = (fl.len(), fr.len());
    let ends = [End { pls: [fl, le].concat(), f: nl, l: lw, left: true }, End { pls: [fr, ri.iter().map(|p| shift(p, -rx)).collect()].concat(), f: nr, l: l - rx, left: false }];
    let same = inst.half_turn() && { let f = |e: &End| { let mut v: Vec<usize> = e.pls[e.f..].iter().map(|p| p.0).collect(); v.sort(); v }; f(&ends[0]) == f(&ends[1]) };
    Plan { sw: b.w / b.k as f32, mid, same, turn: [false; 2], ends, l0: [lw, l - rx], rx, len: l, busy: [false; 2], runs: [0; 2], dry: [0; 2], tag: format!("k{} {:.1} cut {l:.1}", b.k, b.w) }
}

fn sep_for(inst: &Inst, n: usize, f: usize, l: f32, pls: &[Pl], rng: &mut Xoshiro256PlusPlus) -> Result<Separator> {
    let mut prob = SPProblem::new(inst.sp(n, l))?;
    for &(item_idx, d_transf) in pls { prob.place_item(SPPlacement { item_idx, d_transf }); }
    let mut sc = DEFAULT_SPARROW_CONFIG.expl_cfg.separator_config;
    sc.sample_config.n_container_samples = 25; sc.iter_no_imprv_limit = 40; sc.strike_limit = 1;
    sc.n_workers = 1; sc.log_level = log::Level::Debug;
    let mut s = Separator::new(prob, Xoshiro256PlusPlus::seed_from_u64(rng.random()), sc);
    let k: Vec<_> = s.prob.layout().placed_items().keys().take(f).collect();
    s.freeze(k);
    Ok(s)
}

/// Try to separate the end layout `pls` (first `f` pieces fixed) inside length `l`; up to `tries` disruptions.
/// `rough`: return the least overlapping layout when they all fail
fn untangle(inst: &Inst, n: usize, c: &End, l: f32, pls: &[Pl], first: Kick, tries: usize, patience: usize, rough: bool, rng: &mut Xoshiro256PlusPlus, term: &Term) -> Result<Option<End>> {
    use sparrow::util::terminator::Terminator;
    let fr = pls[..c.f].to_vec();
    let mut sep = sep_for(inst, n, c.f, l, pls, rng)?;
    sep.config.iter_no_imprv_limit = patience;
    match first { Kick::None => {} Kick::Cluster => lns(inst, &mut sep), Kick::Swap => disrupt_solution(&mut sep, &DEFAULT_SPARROW_CONFIG.expl_cfg), Kick::Flip => flip_free(inst, &mut sep), Kick::Exch => exchange_free(inst, &mut sep), Kick::Fresh => fresh_free(inst, &mut sep), Kick::Put => put_last(inst, &mut sep) }
    let mut pool: Vec<(SPSolution, f32)> = vec![];
    for _ in 0..tries {
        let (sol, ct) = sep.separate(term, &mut DummySolListener {});
        let loss = ct.get_total_loss();
        let last = rough && tries == pool.len() + 1;
        if loss == 0.0 || last {
            let sol = if last && loss > 0.0 && pool.first().is_some_and(|p| p.1 < loss) { &pool[0].0 } else { &sol };
            let mut rest = to_pls(sol); let mut m = 0;
            for q in &fr { if let Some(i) = rest.iter().position(|p| p.0 == q.0 && p.1.translation() == q.1.translation() && p.1.rotation() == q.1.rotation()) { rest.swap_remove(i); m += 1; } }
            if m != c.f { return Ok(None); } // cannot happen: fixed pieces do not move
            return Ok(Some(End { pls: [fr, rest].concat(), l, f: c.f, left: c.left }));
        }
        if term.kill() { break; }
        let at = pool.partition_point(|(_, o)| *o < loss);
        pool.insert(at, (sol, loss));
        let r: f32 = rng.random::<f32>() * rng.random::<f32>();
        let pick = pool[(r * pool.len() as f32) as usize].0.clone();
        sep.rollback(&pick, None);
        if rng.random_bool(0.5) { lns(inst, &mut sep) } else { disrupt_solution(&mut sep, &DEFAULT_SPARROW_CONFIG.expl_cfg) }
    }
    Ok(None)
}

/// Change the length of an end by `d` at a random place; the fixed pieces move as a whole
fn stretch(e: &End, d: f32, rng: &mut Xoshiro256PlusPlus) -> Vec<Pl> {
    let fx = e.pls[..e.f].iter().map(|p| p.1.translation().0).fold((f32::MAX, f32::MIN), |(a, b), x| (a.min(x), b.max(x)));
    let cut = if e.left { rng.random_range(-1.0..fx.0.max(1.0)) - 1e-2 } else { rng.random_range(fx.1.min(e.l - 1.0)..e.l) + 1e-2 };
    e.pls.iter().enumerate().map(|(i, p)| if if i < e.f { e.left } else { p.1.translation().0 > cut } { shift(p, d) } else { *p }).collect()
}

/// Move the wall of one end inwards until `dl`
fn squeeze(inst: &Inst, n: usize, start: End, seed: u64, fails: usize, dl: Instant, hit: &AtomicBool) -> Result<End> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let term = Term(dl, hit);
    let stop = || hit.load(Relaxed) || Instant::now() >= dl;
    let mut best = start;
    let lp = |c: &mut End| compact_end(inst, c, 3.0, &stop);
    let t: Vec<f32> = std::env::var("TUNEE").unwrap_or("2,1,2,40".into()).split(',').map(|x| x.parse().unwrap()).collect();
    let (tries, min_step, fails) = (t[0] as usize, t[1], (t[2] as usize).min(fails));
    let mut step = t.get(4).copied().unwrap_or(6.0);
    let mut bad = 0;
    let mut lp_l = f32::MAX; // length after the last joint compaction
    while !stop() && bad < fails {
        let d = step;
        let mv = stretch(&best, -d, &mut rng);
        if let Some(e) = untangle(inst, n, &best, best.l - d, &mv, Kick::None, tries, t[3] as usize, false, &mut rng, &term)? { best = e; step = (step * 1.3).min(12.0); bad = 0; } else {
            step = (step * 0.5).max(min_step); bad += 1;
            if lp_l - best.l > 0.5 { let l = best.l; lp(&mut best); lp_l = best.l; if l - best.l > 0.5 { bad = 0; } }
        }
    }
    Ok(best)
}

/// Basin hopping for one end: widen it a little, re-place a cluster or swap two pieces, separate, compact all its pieces together
fn hop(inst: &Inst, n: usize, start: End, seed: u64, dl: Instant, hit: &AtomicBool) -> Result<End> { hop_at(inst, n, start, seed, dl, hit, 1.0) }

/// `hot`: factor on the length that may be lost from hop to hop
fn hop_at(inst: &Inst, n: usize, start: End, seed: u64, dl: Instant, hit: &AtomicBool, hot: f32) -> Result<End> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let term = Term(dl, hit);
    let stop = || hit.load(Relaxed) || Instant::now() >= dl;
    let t: Vec<f32> = std::env::var("TUNEH").unwrap_or("10,1,1,15,5,15,8".into()).split(',').map(|x| x.parse().unwrap()).collect(); // widest, tries, temperature mm, patience, repair steps, longest layout and deepest overlap worth repairing
    let mut t = t; t[2] *= hot;
    let mut best = start.clone();
    let mut cur = start;
    let km: Vec<f32> = std::env::var("KICKS").unwrap_or("0.3,0.2,0.15".into()).split(',').map(|x| x.parse().unwrap()).collect(); // share of flips, exchanges, swaps; the rest reinserts a cluster
    let (mut nh, mut ok, mut up, t0) = (0, 0, 0, Instant::now());
    let (mut tries, mut good, mut won) = ([0; 5], [0; 5], [0; 5]);
    let (mut ts, mut tr, mut tc) = (0f32, 0f32, 0f32);
    while !stop() {
        nh += 1;
        let d = rng.random_range(0.0..t[0]);
        let p = stretch(&cur, d, &mut rng);
        let u: f32 = rng.random();
        let kick = if u < km[0] { Kick::Flip } else if u < km[0] + km[1] { Kick::Exch } else if u < km[0] + km[1] + km[2] { Kick::Swap } else { Kick::Cluster };
        let ki = kick as usize; tries[ki] += 1;

        let a = Instant::now();
        let e = untangle(inst, n, &cur, cur.l + d, &p, kick, t[1] as usize, t[3] as usize, true, &mut rng, &term)?;
        ts += a.elapsed().as_secs_f32();
        let Some(mut e) = e else { continue };
        if stop() { break; }
        // small overlaps that are left disappear when all pieces and the wall move together
        let a = Instant::now();
        let rp = crate::endlp::repair(inst, &e.pls, e.l, e.f, e.left, 4.0, t[4] as usize, cur.l + t[5], t[6] as f64, &stop);
        tr += a.elapsed().as_secs_f32();
        let Some((p, g)) = rp else { continue };
        e.pls = if e.left { p.iter().map(|p| shift(p, g)).collect() } else { p }; e.l += g;
        ok += 1; good[ki] += 1;
        let a = Instant::now();
        compact_end(inst, &mut e, 3.0, &stop);
        tc += a.elapsed().as_secs_f32();
        if e.l < best.l - 0.01 { up += 1; won[ki] += 1; best = e.clone(); }
        if e.l < cur.l - t[2] * rng.random::<f32>().ln() { cur = e; }
        if cur.l > best.l + 4.0 * t[2] { cur = best.clone(); }
    }
    if std::env::var("CMPLOG").is_ok() { eprintln!("HOPS {nh} separated {ok} better {up} KICKS {tries:?} {good:?} {won:?} secs separation {ts:.1} repair {tr:.1} compaction {tc:.1} in {:.1}s", t0.elapsed().as_secs_f32()); }
    Ok(best)
}

#[derive(Clone, Copy, PartialEq)]
enum Kick { None, Cluster, Swap, Flip, Exch, /** re-place a third up to all of the free pieces */ Fresh, /** find a place for the last piece */ Put }

/// All pieces of the end and its wall move together
fn compact_end(inst: &Inst, c: &mut End, tr: f64, stop: &dyn Fn() -> bool) {
    let (p, d) = crate::endlp::shorten(inst, &c.pls, c.l, c.f, c.left, tr, 14, stop);
    if d > 0.0 { c.pls = if c.left { p.iter().map(|p| shift(p, -d)).collect() } else { p }; c.l -= d; }
}

/// A new packing of the free pieces of an end from scratch (all of them or those around a random one), then the usual shortening
fn restart(inst: &Inst, n: usize, c: &End, seed: u64, sec: f32, dl: Instant, hit: &AtomicBool) -> Result<Option<End>> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let d = rng.random_range(15.0..45.0);
    let p = stretch(c, d, &mut rng);
    let Some(mut e) = untangle(inst, n, c, c.l + d, &p, Kick::Fresh, 4, 40, false, &mut rng, &Term(dl, hit))? else { return Ok(None) };
    compact_end(inst, &mut e, 8.0, &|| Instant::now() >= dl);
    if e.l > c.l + 25.0 { return Ok(None); } // hopping gains about 10 mm in the time given
    Ok(Some(hop(inst, n, e, rng.random(), dl.min(Instant::now() + Duration::from_secs_f32(sec)), hit)?))
}

/// One free piece of `a` goes to the other end `b`, or two pieces of different types change ends. Returns the ends and the types that moved
fn trade(inst: &Inst, n: usize, a: &End, b: &End, seed: u64, sec: f32, dl: Instant, hit: &AtomicBool) -> Result<Option<(End, End, usize, Option<usize>)>> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let top = inst.items.iter().map(|i| i.area()).fold(0.0, f32::max);
    let big = |e: &End| (e.f..e.pls.len()).filter(|i| inst.items[e.pls[*i].0].area() > 0.01 * top).collect::<Vec<_>>();
    let (u, v) = (big(a), big(b));
    if u.len() < 3 || v.len() < 3 { return Ok(None); }
    let i = u[rng.random_range(0..u.len())]; let t = a.pls[i].0;
    let j = if rng.random_bool(0.65) { let v: Vec<usize> = v.into_iter().filter(|j| b.pls[*j].0 != t).collect(); if v.is_empty() { None } else { Some(v[rng.random_range(0..v.len())]) } } else { None };
    let q = j.map(|j| b.pls[j].0);
    let ar = |t: Option<usize>| t.map_or(0.0, |t| inst.items[t].area() / inst.w as f32);
    let mut one = |e: &End, gone: Option<usize>, new: Option<usize>| -> Result<Option<End>> {
        let mut c = e.clone(); let d = (ar(new) - ar(gone.map(|g| e.pls[g].0))).max(0.0) + rng.random_range(1.0..8.0);
        if let Some(g) = gone { c.pls.remove(g); }
        let mut p = stretch(&c, d, &mut rng);
        if let Some(t) = new { p.push((t, DTransformation::new(rng.random_range(0.0..6.28), (rng.random_range(0.3..0.7) * c.l, inst.w as f32 / 2.0)))); }
        let Some(mut r) = untangle(inst, n, &c, c.l + d, &p, if new.is_some() { Kick::Put } else { Kick::None }, 3, 30, false, &mut rng, &Term(dl, hit))? else { return Ok(None) };
        compact_end(inst, &mut r, 6.0, &|| Instant::now() >= dl);
        Ok(Some(r))
    };
    let Some(x) = one(b, j, Some(t))? else { return Ok(None) };
    let Some(y) = one(a, Some(i), q)? else { return Ok(None) };
    if x.l + y.l > a.l + b.l + 25.0 { return Ok(None); }
    let half = |s: u64, e: End| hop(inst, n, e, s, dl.min(Instant::now() + Duration::from_secs_f32(sec / 2.0)), hit);
    let (x, y) = (half(seed ^ 1, x)?, half(seed ^ 2, y)?);
    Ok(Some((y, x, t, q)))
}

/// The same end after a half turn of the fabric, set against the fixed pieces of `to` (same pieces, other side)
fn half_turn(inst: &Inst, from: &End, to: &End, n: usize, seed: u64, dl: Instant, hit: &AtomicBool) -> Result<Option<End>> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let h = (inst.w - 2.0 * crate::inst::PAD) as f32;
    let turn = |p: &Pl| { let (x, y) = p.1.translation(); (p.0, DTransformation::new(p.1.rotation() + std::f32::consts::PI, (from.l - x, h - y))) };
    // the fixed pieces of both sides tell how far the pattern has to move along the fabric: median over pairs of equal pieces
    let fr: Vec<Pl> = from.pls[..from.f].iter().map(turn).collect();
    let c: Vec<f32> = fr.iter().flat_map(|a| to.pls[..to.f].iter().filter(|b| b.0 == a.0 && (b.1.translation().1 - a.1.translation().1).abs() < 25.0 && (b.1.rotation() - a.1.rotation()).cos() > 0.985).map(|b| b.1.translation().0 - a.1.translation().0)).collect();
    let Some((m, dx)) = c.iter().map(|d| (c.iter().filter(|e| (**e - d).abs() < 12.0).count(), *d)).max_by_key(|x| x.0) else { return Ok(None) };
    if m < to.f.min(from.f) / 3 { return Ok(None); }
    // new wall position in the frame of `to`; its fixed pieces stay relative to the open side
    let l = if to.left { to.l - dx } else { from.l + dx };
    let sh = if to.left { -dx } else { 0.0 };
    let free: Vec<Pl> = from.pls[from.f..].iter().map(turn).map(|p| shift(&p, dx + sh)).collect();
    if l >= to.l - 0.5 { return Ok(None); }
    let p: Vec<Pl> = to.pls[..to.f].iter().map(|p| shift(p, sh)).chain(free).collect();
    for more in [0.0, 1.5, 4.0] { // a little extra length when the pattern is not exactly symmetric
        if l + more >= to.l - 0.5 { break; }
        let q = if more > 0.0 { let e = End { pls: p.clone(), f: to.f, l, left: to.left }; stretch(&e, more, &mut rng) } else { p.clone() };
        if let Some(e) = untangle(inst, n, to, l + more, &q, Kick::None, 2, 40, false, &mut rng, &Term(dl, hit))? { return Ok(Some(e)); }
    }
    Ok(None)
}

/// `n` sets on the fabric: the middle repeats a block unchanged, the search works on the two ends only, one after the other and independently.
/// Several blocks and cuts compete; the plan closest to the fabric length gets the time.
pub fn caps(inst: &Inst, blocks: &[Block], n: usize, th: usize, seed: u64, dl: Instant, log: bool) -> Result<Option<(Vec<Pl>, usize)>> { caps_more(inst, blocks, n, th, seed, dl, log, &mut vec![]) }

/// `keep`: plans of earlier calls for the same `n`; they compete with the plans of new blocks
pub fn caps_more(inst: &Inst, blocks: &[Block], n: usize, th: usize, seed: u64, dl: Instant, log: bool, keep: &mut Vec<Plan>) -> Result<Option<(Vec<Pl>, usize)>> {
    let l = inst.inner_l();
    let env = |k: &str, d: f32| std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d);
    let (cap, np) = (env("CAPW", 1.2) * inst.dmax, env("NPLAN", 12.0) as usize);
    let (dryc, bonus) = (env("DRY", 10.0), env("BONUS", 20.0));
    let t0 = Instant::now();
    let slice = (dl - t0).mul_f32(0.12);
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    // candidates: the shortest cuts of every block that is dense enough, two different cuts at least 5 mm apart
    let mut c: Vec<(f32, f32, usize)> = vec![];
    for (i, b) in blocks.iter().enumerate().filter(|(_, b)| n as f32 * b.w / (b.k as f32) < l) {
        let mut own: Vec<(f32, f32, usize)> = vec![];
        for (len, x0) in cuts(inst, b, n) { if own.iter().all(|o| (o.1 - x0).abs() > 5.0) { own.push((len, x0, i)); } if own.len() >= np { break; } }
        c.extend(own);
    }
    c.sort_by(|a, b| a.0.total_cmp(&b.0));
    let mut u: Vec<(f32, f32, usize)> = vec![]; // refined copies of the same block give the same cut
    for x in c { if u.iter().all(|o| (o.0 - x.0).abs() > 0.5) { u.push(x); } }
    u.retain(|o| keep.iter().all(|p| (p.len - o.0).abs() > 0.5));
    let mut c = u;
    c.truncate(np);
    let mut plans: Vec<Plan> = c.iter().map(|&(len, x0, i)| plan(inst, &blocks[i], n, len, x0, cap, &mut rng)).filter(|p| p.ends.iter().all(|e| e.f > 0 && e.pls.len() > e.f + 1)).collect();
    plans.append(keep);
    if plans.is_empty() { return Ok(None); }
    plans.sort_by(|a, b| a.length().total_cmp(&b.length()));
    for p in plans.iter_mut() { p.busy = [false; 2]; p.dry = [0; 2]; }
    if log { for p in &plans { eprintln!("  {} same {} over {:.1}; pieces fixed+free {}+{} {}+{}", p.tag, p.same, p.len - l, p.ends[0].f, p.ends[0].pls.len() - p.ends[0].f, p.ends[1].f, p.ends[1].pls.len() - p.ends[1].f); } }
    for p in plans.iter().filter(|p| p.len <= l) { if let Some(p) = attempt(inst, n, &p.layout(), &[], 1, seed, Instant::now() + Duration::from_secs(1), Disrupt::Lns)? { return Ok(Some((p, 0))); } }
    let plans = std::sync::Mutex::new(plans);
    let hit = AtomicBool::new(false);
    let r: Vec<Option<(Vec<Pl>, usize)>> = crate::par(th, |i| {
        let mut round = 0u64;
        while Instant::now() < dl && !hit.load(Relaxed) {
            round += 1;
            let (x, s, e, kind, own) = {
                let mut g = plans.lock().unwrap();
                // least remaining length first, with a handicap for runs without gain and the usual first gain assumed for ends not searched yet
                let Some((x, s)) = (0..g.len()).flat_map(|x| [(x, 0), (x, 1)]).filter(|(x, s)| !g[*x].busy[*s])
                    .min_by(|a, b| { let f = |(x, s): (usize, usize)| g[x].length() + dryc * g[x].dry[s] as f32 + 0.1 * g[x].runs[s] as f32 - if g[x].turn[s] { 1e4 } else { 0.0 } - bonus * g[x].runs.iter().map(|r| match r { 0 => 1.0, 1 => 0.4, _ => 0.0 }).sum::<f32>(); f(*a).total_cmp(&f(*b)) }) else { std::thread::sleep(Duration::from_millis(5)); continue };
                g[x].busy[s] = true; g[x].runs[s] += 1;
                // compact all plans as they are; then squeeze the best step by step, then hop from one local optimum to the next
                let (e, kind) = if g[x].turn[s] { (g[x].ends[1 - s].clone(), 3) } else { (g[x].ends[s].clone(), if g[x].runs[s] == 1 { 2 } else if g[x].runs[s] == 2 || g[x].dry[s] % 4 == 3 { 0 } else { 1 }) };
                if kind == 3 { g[x].turn[s] = false; }
                (x, s, e, kind, g[x].ends[s].clone())
            };
            let (sd, end) = (seed * 1000 + 100 * i as u64 + round, (Instant::now() + slice).min(dl));
            let e = if kind == 3 { half_turn(inst, &e, &own, n, sd, end, &hit).ok()?.unwrap_or(own) } else { if kind == 2 { let mut e = e; compact_end(inst, &mut e, 5.0, &|| Instant::now() >= end); e } else if kind == 1 { hop(inst, n, e, sd, end, &hit).ok()? } else { squeeze(inst, n, e, sd, 99, end, &hit).ok()? } };
            let mut g = plans.lock().unwrap();
            let p = &mut g[x];
            let l1 = p.ends[s].l;
            p.busy[s] = false;
            if e.l < l1 - 0.3 || kind == 2 { p.dry[s] = 0; } else { p.dry[s] += (kind != 3) as usize; }
            if e.l < l1 { p.ends[s] = e; if p.same && l1 - p.ends[s].l > 1.0 && kind != 3 { p.turn[1 - s] = true; } }
            if log { eprintln!("  {:.1}s {} side {s} run {} kind {kind}: -{:.1} -> over {:.1}", t0.elapsed().as_secs_f32(), p.tag, p.runs[s], l1 - p.ends[s].l, p.length() - l); }
            if p.length() <= l {
                let q = p.layout();
                drop(g);
                // normally nothing is left to separate here
                if let Some(p) = attempt(inst, n, &q, &[], 1, seed, dl.max(Instant::now() + Duration::from_secs(1)), Disrupt::Lns).ok()? { hit.store(true, Relaxed); return Some((p, i)); }
            }
        }
        None
    });
    if log { let g = plans.lock().unwrap(); let p = g.iter().min_by(|a, b| a.length().total_cmp(&b.length())).unwrap(); eprintln!("  COST {:.1}", p.length() - n as f32 * p.sw); }
    *keep = plans.into_inner().unwrap();
    keep.sort_by(|a, b| a.length().total_cmp(&b.length()));
    keep.truncate(2 * np);
    Ok(r.into_iter().flatten().next())
}

// ---------------------------------------------------------------------------------------------------------------------------------------
// Ends of a pattern with 180-degree symmetry. The half turn of a right end is a left end of the same pattern, so all ends are kept in one
// form (wall on the left) and any two of them whose pieces add up to `n` sets make a whole fabric.

/// A left end of the pattern of block `blk`. Pattern copies with x >= `xc` (pattern coordinates) are unchanged, the free pieces of `e` replace the others.
#[derive(Clone)]
struct Side { e: End, /** pattern coordinate of the wall when the end was `l0` long */ x0: f32, l0: f32, xc: f32, blk: usize, /** pieces per type left of the centres C0 and C1 */ cnt: [Vec<i32>; 2], busy: usize, runs: usize, dry: usize, /** how often the free zone was widened */ wide: usize, /** small pieces per type that went to the holes of the pattern */ out: Vec<i32> }
impl Side { fn wall(&self) -> f32 { self.x0 + self.l0 - self.e.l } }

/// Ends `i` and `j` of the same pattern; the fabric is `base` - wall(i) - wall(j) long
struct Couple { i: usize, j: usize, base: f32 }

#[derive(Default)]
pub struct Pool { n: usize, blocks: Vec<Block>, /** size and period of the blocks as they came */ src: Vec<(usize, f32)>, /** per block: poses in its holes for further copies of small pieces, once per period */ vac: Vec<Vec<Pl>>, sides: Vec<Side>, pairs: Vec<Couple>, /** mm too long at the last try with wider ends */ tested: f32, /** whole-sheet squeeze: running, unused, start when at most this much too long, best gain */ sheet: (usize, f32, f32, f32),
    /** squeezed pairs of ends and how much too long they were before */ tried: Vec<(usize, usize, f32)>, /** longest squeeze so far, s */ sqsec: f32 }

/// Holes of a symmetric block that take further copies of its small pieces (below `amax` of the largest piece), each with its half-turn image.
/// The pattern repeats many times between the ends, so one hole per period relieves the ends of all copies of a small piece.
/// `tight`: a hole that is a little too small may be widened by moving all pieces of the block (which is returned too), the period stays nearly the same.
fn vacancies(inst: &Inst, b: &Block, n: usize, seed: u64, amax: f32, sec: f32, tight: bool) -> (Block, Vec<Pl>) {
    let mut b = b.clone();
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let t0 = Instant::now();
    type Poly = (Vec<(f32, f32)>, [f32; 4]);
    let h = crate::inst::SEP / 2.0 + 0.01;
    let ymax = (inst.w - 2.0 * crate::inst::PAD) as f32 - h;
    let poly_s = |p: &Pl, dx: f32, z: f32| -> Poly { // `z`: size of the piece (1 = full)
        let (s, c) = p.1.rotation().sin_cos(); let (x, y) = p.1.translation();
        let v: Vec<(f32, f32)> = inst.items[p.0].shape_cd().vertices().iter().map(|q| (z * (q.0 * c - q.1 * s) + x + dx, z * (q.0 * s + q.1 * c) + y)).collect();
        let b = v.iter().fold([f32::MAX, f32::MAX, f32::MIN, f32::MIN], |b, q| [b[0].min(q.0), b[1].min(q.1), b[2].max(q.0), b[3].max(q.1)]);
        (v, b)
    };
    let poly = |p: &Pl, dx: f32| poly_s(p, dx, 1.0);
    let inside = |v: &[(f32, f32)], q: (f32, f32)| { let mut r = false; for i in 0..v.len() { let (a, c) = (v[i], v[(i + 1) % v.len()]); if (a.1 > q.1) != (c.1 > q.1) && q.0 < (c.0 - a.0) * (q.1 - a.1) / (c.1 - a.1) + a.0 { r = !r; } } r };
    let hits = |p: &Poly, q: &Poly| -> bool {
        if p.1[0] > q.1[2] || q.1[0] > p.1[2] || p.1[1] > q.1[3] || q.1[1] > p.1[3] { return false; }
        let cr = |o: (f32, f32), a: (f32, f32), b: (f32, f32)| (a.0 - o.0) * (b.1 - o.1) - (a.1 - o.1) * (b.0 - o.0);
        for i in 0..q.0.len() {
            let (c, d) = (q.0[i], q.0[(i + 1) % q.0.len()]);
            if c.0.min(d.0) > p.1[2] || c.0.max(d.0) < p.1[0] || c.1.min(d.1) > p.1[3] || c.1.max(d.1) < p.1[1] { continue; }
            for j in 0..p.0.len() { let (a, b) = (p.0[j], p.0[(j + 1) % p.0.len()]); if cr(a, b, c) * cr(a, b, d) <= 0.0 && cr(c, d, a) * cr(c, d, b) <= 0.0 { return true; } }
        }
        inside(&q.0, p.0[0]) || inside(&p.0, q.0[0])
    };
    let mut obst: Vec<Poly> = b.pls.iter().flat_map(|p| [-1.0, 0.0, 1.0].map(|j| poly(p, j * b.w))).filter(|p| p.1[2] > -200.0 && p.1[0] < b.w + 200.0).collect();
    // points of the free fabric with their distance to the pieces
    let mut pts: Vec<(f32, f32, f32)> = vec![];
    for _ in 0..12000 {
        let q = (rng.random_range(0.0..b.w), rng.random_range(h..ymax)); let mut r = 60f32;
        for (v, bb) in &obst {
            if q.0 < bb[0] - r || q.0 > bb[2] + r || q.1 < bb[1] - r || q.1 > bb[3] + r { continue; }
            if inside(v, q) { r = -1.0; break; }
            for i in 0..v.len() { let (a, c) = (v[i], v[(i + 1) % v.len()]); let e = (c.0 - a.0, c.1 - a.1); let t = (((q.0 - a.0) * e.0 + (q.1 - a.1) * e.1) / (e.0 * e.0 + e.1 * e.1).max(1e-9)).clamp(0.0, 1.0); r = r.min((q.0 - a.0 - t * e.0).hypot(q.1 - a.1 - t * e.1)); }
        }
        if r > 2.0 { pts.push((q.0, q.1, r)); }
    }
    let top = inst.items.iter().map(|i| i.area()).fold(0.0, f32::max);
    let mut ts: Vec<usize> = (0..inst.pieces.len()).filter(|t| inst.pieces[*t].qty > 0 && inst.items[*t].area() < amax * top).collect();
    ts.sort_by(|a, c| inst.items[*c].area().total_cmp(&inst.items[*a].area()));
    let per = ((inst.inner_l() - 3.8 * inst.dmax) / b.w).floor().max(1.0);
    let mut out: Vec<Pl> = vec![];
    for &t in &ts {
        let until = t0.elapsed().as_secs_f32() + sec / ts.len() as f32;
        // widest direction and half width of the piece
        let v = poly(&(t, DTransformation::new(0.0, (0.0, 0.0))), 0.0).0;
        let (hw, dir, hl) = (0..90).map(|a| { let (s, c) = (a as f32 * 2f32.to_radians()).sin_cos(); let f = |x: f32, y: f32| { let (a, b) = v.iter().map(|q| q.0 * x + q.1 * y).fold((f32::MAX, f32::MIN), |(a, b), x| (a.min(x), b.max(x))); (b - a) / 2.0 }; (f(-s, c), a as f32 * 2f32.to_radians(), f(c, s)) }).min_by(|a, b| a.0.total_cmp(&b.0)).unwrap();
        // the ends hold about three sets of pieces; an orbit gives two places per period
        let want = ((2.0f32.min(n as f32 / 4.0) * 1.5 * inst.pieces[t].qty as f32) / (2.0 * per)).ceil().max(1.0) as usize;
        let own: Vec<(f32, f32, f32)> = pts.iter().copied().filter(|p| p.2 > 0.65 * hw).collect();
        if own.is_empty() { continue; }
        let mut close: Vec<(f32, Pl)> = vec![]; // places that are a little too small
        let (mut got, mut m) = (0, 0u32);
        while got < want {
            m += 1; if m % 16 == 0 && t0.elapsed().as_secs_f32() > until { break; }
            let q = own[rng.random_range(0..own.len())];
            let a: f32 = rng.random_range(0.0..std::f32::consts::TAU);
            let u = rng.random_range(-1.0..1.0) * (hl - hw).max(0.0); let (s, c) = (a + dir).sin_cos();
            let mut p: Pl = (t, DTransformation::new(a, (q.0 + u * c, q.1 + u * s)));
            // a smaller copy first, which grows while it finds its place by small random moves
            let fits = |p: &Pl, z: f32, ob: &[Poly]| { let g = poly_s(p, 0.0, z); g.1[1] >= h && g.1[3] <= ymax && !ob.iter().any(|o| hits(&g, o)) };
            let mut z = 0.75;
            if !fits(&p, z, &obst) { continue; }
            let near: Vec<Poly> = { let g = poly_s(&p, 0.0, 1.5); obst.iter().filter(|o| o.1[2] > g.1[0] - 30.0 && o.1[0] < g.1[2] + 30.0 && o.1[3] > g.1[1] - 30.0 && o.1[1] < g.1[3] + 30.0).cloned().collect() };
            let (p0, mut bad) = (p, 0);
            while z < 1.0 && bad < 80 {
                let (z1, m) = ((z + 0.03f32).min(1.0), rng.random_range(0.05..2.5f32));
                let (x, y) = p.1.translation();
                let r: Pl = (t, DTransformation::new(p.1.rotation() + rng.random_range(-1.0..1.0) * m / hl, (x + rng.random_range(-m..m), y + rng.random_range(-m..m))));
                let d = r.1.translation(); let o = p0.1.translation();
                if (d.0 - o.0).abs() < 28.0 && (d.1 - o.1).abs() < 28.0 && fits(&r, z1, &near) { p = r; z = z1; bad = 0; } else { bad += 1; if bad % 4 == 0 && fits(&r, z, &near) && (d.0 - o.0).abs() < 28.0 && (d.1 - o.1).abs() < 28.0 { p = r; } }
            }
            if z < 1.0 {
                if z >= 0.84 { let c = |q: &Pl| { let (a, b) = (q.1.translation(), p.1.translation()); (a.0 - b.0).hypot(a.1 - b.1) > 15.0 || (q.1.rotation() - p.1.rotation()).cos() < 0.9 };
                    if let Some(o) = close.iter_mut().find(|o| !c(&o.1)) { if z > o.0 { *o = (z, p); } } else { close.push((z, p)); } }
                continue;
            }
            if !fits(&p, 1.0, &obst) { continue; }
            let g = poly(&p, 0.0);
            let im = turn(inst, &p, 0.0); let im = shift(&im, ((p.1.translation().0 - im.1.translation().0) / b.w).round() * b.w);
            if [-1.0, 0.0, 1.0].iter().any(|j| hits(&g, &poly(&im, j * b.w))) || hits(&g, &poly(&p, b.w)) { continue; }
            for r in [p, im] { for j in [-1.0, 0.0, 1.0] { obst.push(poly(&r, j * b.w)); } out.push(r); }
            got += 1;
        }
        if !tight || got >= want { continue; }
        close.sort_by(|a, b| b.0.total_cmp(&a.0));
        // the holes are worth about a third of the area that leaves the ends
        let more = 0.6 * (inst.pieces[t].qty as f32) * inst.items[t].area() / inst.w as f32 * b.k as f32 / n as f32;
        for (z, p) in close.into_iter().take(4) {
            if got >= want { break; }
            let im = turn(inst, &p, 0.0);
            let all = Block { k: b.k, w: b.w, pls: [&b.pls[..], &out, &[p, im]].concat() };
            let c = crate::compact::compact_with(inst, &all, Instant::now() + Duration::from_secs(2), crate::compact::Opt { sym: true, deep: 40.0, ..Default::default() });
            let (u, v) = (c.pls[c.pls.len() - 2].1.translation(), p.1.translation());
            // a failed compaction gives the block back as it was: the piece may lie left or right of the period then (x < 0 or x > w)
            let same = c.w == b.w && { let d = (u.0 - v.0).rem_euclid(b.w); d.min(b.w - d) < 1e-3 } && (u.1 - v.1).abs() < 1e-3;
            if std::env::var("CMPLOG").is_ok() { eprintln!("  hole of type {t} at size {z:.2}: {} period {:+.3}, allowed {more:.3}", if same { "failed" } else { "widened" }, c.w - b.w); }
            if same || c.w > b.w + more || !crate::compact::is_sym(inst, &c) { continue; }
            // the new pieces, a little smaller, must be clear of everything, their own images included
            let cl = c.pls.len();
            if (cl - 2..cl).any(|i| { let g = poly_s(&c.pls[i], 0.0, 0.95); (0..cl).any(|j| [-1.0, 0.0, 1.0].iter().any(|s| (j != i || *s != 0.0) && hits(&g, &poly(&c.pls[j], s * c.w)))) }) { if std::env::var("CMPLOG").is_ok() { eprintln!("  hole of type {t}: still overlaps, refused"); } continue; }
            let m = b.pls.len();
            b = Block { k: b.k, w: c.w, pls: c.pls[..m].to_vec() }; out = c.pls[m..].to_vec(); got += 1;
            obst = b.pls.iter().chain(&out).flat_map(|p| [-1.0, 0.0, 1.0].map(|j| poly(p, j * b.w))).filter(|p| p.1[2] > -200.0 && p.1[0] < b.w + 200.0).collect();
        }
    }
    (b, out)
}

const FAR: f32 = 3.0; // the two centres of the counts are this many periods behind the wall

fn turn(inst: &Inst, p: &Pl, c2: f32) -> Pl { let (x, y) = p.1.translation(); (p.0, DTransformation::new(p.1.rotation() + std::f32::consts::PI, (c2 - x, (inst.w - 2.0 * crate::inst::PAD) as f32 - y))) }

impl Pool {
    /** number of sets the ends are made for */ pub fn sets(&self) -> usize { if self.pairs.is_empty() { 0 } else { self.n } }
    pub fn length(&self) -> f32 { self.pairs.iter().map(|c| self.len(c)).fold(f32::MAX, f32::min) }
    fn len(&self, c: &Couple) -> f32 { c.base - self.sides[c.i].wall() - self.sides[c.j].wall() }

    /// Left end of the piece set `v` (pattern coordinates) behind a wall at `x`; None when the pattern is not untouched behind the free part
    fn side(inst: &Inst, b: &Block, blk: usize, v: &[Pl], x: f32, cap: f32, half: f32) -> Option<Side> {
        let m = (x / b.w).floor() * b.w; let x = x - m;
        let v: Vec<Pl> = v.iter().map(|p| shift(p, -m)).collect();
        let far = x + half;
        let all: Vec<Pl> = b.pls.iter().flat_map(|p| (-1..=(FAR as i32 + 2)).map(move |j| shift(p, j as f32 * b.w))).collect();
        // the free part reaches at least to the last pattern piece that is not used
        let used = |q: &Pl| v.iter().any(|p| p.0 == q.0 && (p.1.translation().0 - q.1.translation().0).abs() < 0.1 && (p.1.translation().1 - q.1.translation().1).abs() < 0.1);
        let gap = all.iter().filter(|q| q.1.translation().0 < far && !used(q)).map(|q| q.1.translation().0).fold(f32::MIN, f32::max);
        let xc = (x + cap).max(gap + 0.5);
        if xc > x + 2.0 * b.w.max(cap) { return None; }
        let free: Vec<Pl> = v.iter().filter(|p| p.1.translation().0 < xc).map(|p| shift(p, -x)).collect();
        let lw = free.iter().map(|p| ext(inst, p).1).fold(0.0, f32::max) + 5.0;
        let fixed: Vec<Pl> = all.iter().filter(|p| p.1.translation().0 >= xc).map(|p| shift(p, -x)).filter(|p| ext(inst, p).0 < lw).collect();
        if fixed.is_empty() || free.len() < 2 { return None; }
        let cnt = [0.0, 0.5].map(|s| { let c = (s + FAR) * b.w; let mut n = vec![0i32; inst.pieces.len()]; for p in &free { n[p.0] += 1; } for p in &all { let t = p.1.translation().0; if t >= xc && t < c { n[p.0] += 1; } } n });
        Some(Side { e: End { f: fixed.len(), pls: [fixed, free].concat(), l: lw, left: true }, x0: x, l0: lw, xc, blk, cnt, busy: 0, runs: 0, dry: 0, wide: 0, out: vec![0; inst.pieces.len()] })
    }

    fn add(&mut self, s: Side) {
        if self.sides.iter().any(|o| o.blk == s.blk && o.cnt == s.cnt && (o.x0 - s.x0).abs() < 0.5 && o.e.pls.len() == s.e.pls.len()) { return; }
        self.sides.push(s);
    }

    /// All pairs of ends that together with the pattern between them hold `n` sets
    fn couple(&mut self, inst: &Inst) {
        self.pairs.clear();
        for i in 0..self.sides.len() { for j in i..self.sides.len() {
            let (a, b) = (&self.sides[i], &self.sides[j]);
            if a.blk != b.blk { continue; }
            let bl = &self.blocks[a.blk];
            for s in 0..2 {
                let mut m = None; let mut ok = true;
                for (t, p) in inst.pieces.iter().enumerate().filter(|(_, p)| p.qty > 0) {
                    let (d, q) = ((self.n * p.qty) as i32 - a.cnt[s][t] - b.cnt[s][t], (bl.k * p.qty) as i32);
                    if self.vac[a.blk].iter().any(|v| v.0 == t) { continue; }
                    if d % q != 0 || m.is_some_and(|m| m != d / q) { ok = false; break; }
                    m = Some(d / q);
                }
                if let (true, Some(m)) = (ok, m) { // the small pieces that are missing have to fit into the holes between the ends
                    let base = (2.0 * (s as f32 * 0.5 + FAR) + m as f32) * bl.w;
                    let mut sl = None;
                    ok = inst.pieces.iter().enumerate().filter(|(t, p)| p.qty > 0 && self.vac[a.blk].iter().any(|v| v.0 == *t)).all(|(t, p)| {
                        let need = (self.n * p.qty) as i32 - a.cnt[s][t] - b.cnt[s][t] - m * (bl.k * p.qty) as i32;
                        need == 0 || need > 0 && sl.get_or_insert_with(|| self.slots(inst, a, b, base)).iter().filter(|v| v.0 == t).count() as i32 >= need
                    });
                }
                if let (true, Some(m)) = (ok, m) { self.pairs.push(Couple { i, j, base: (2.0 * (s as f32 * 0.5 + FAR) + m as f32) * bl.w }); }
            }
        } }
    }

    fn layout(&self, inst: &Inst, c: &Couple) -> Vec<Pl> {
        let (a, b) = (&self.sides[c.i], &self.sides[c.j]); let bl = &self.blocks[a.blk]; let l = self.len(c);
        let mut v: Vec<Pl> = a.e.pls[a.e.f..].to_vec();
        for p in &bl.pls { for j in -1..=(self.n / bl.k) as i32 + 2 { let q = shift(p, j as f32 * bl.w); let x = q.1.translation().0; if x >= a.xc && c.base - x >= b.xc { v.push(shift(&q, -a.wall())); } } }
        v.extend(b.e.pls[b.e.f..].iter().map(|p| turn(inst, p, l)));
        let mut need: Vec<i32> = inst.pieces.iter().map(|p| (p.qty * self.n) as i32).collect();
        for p in &v { need[p.0] -= 1; }
        if need.iter().any(|x| *x > 0) {
            let mut s = self.slots(inst, a, b, c.base); let m = (a.x0 + a.l0 + c.base - b.x0 - b.l0) / 2.0;
            s.sort_by(|p, q| (p.1.translation().0 - m).abs().total_cmp(&(q.1.translation().0 - m).abs()));
            for p in s { if need[p.0] > 0 { need[p.0] -= 1; v.push(shift(&p, -a.wall())); } }
        }
        v
    }

    /// Free places in the holes of the pattern between the two ends (pattern coordinates)
    fn slots(&self, inst: &Inst, a: &Side, b: &Side, base: f32) -> Vec<Pl> {
        let (lo, hi, w) = (a.x0 + a.l0, base - b.x0 - b.l0, self.blocks[a.blk].w);
        self.vac[a.blk].iter().flat_map(|p| (-1..=(self.n / self.blocks[a.blk].k) as i32 + 2).map(move |j| shift(p, j as f32 * w))).filter(|p| { let e = ext(inst, p); e.0 > lo && e.1 < hi }).collect()
    }

    /// Small pieces of an end go to the holes of the pattern (`vac`), as many as surely find a place there
    fn strip(&self, inst: &Inst, s: &mut Side) -> bool {
        let (vac, w) = (&self.vac[s.blk], self.blocks[s.blk].w);
        let per = ((inst.inner_l() - 3.8 * inst.dmax) / w).floor().max(0.0) as i32; // periods that no end reaches
        let mut any = false;
        for t in 0..inst.pieces.len() {
            let lim = vac.iter().filter(|p| p.0 == t).count() as i32 * per / 2;
            while s.out[t] < lim && s.e.pls.len() > s.e.f + 2 {
                let Some(i) = (s.e.f..s.e.pls.len()).find(|i| s.e.pls[*i].0 == t) else { break };
                s.e.pls.remove(i); s.out[t] += 1; for c in s.cnt.iter_mut() { c[t] -= 1; } any = true;
            }
        }
        any
    }

    /// New candidates from the blocks; the pieces that leave are chosen in `var` ways
    fn fill(&mut self, inst: &Inst, blocks: &[Block], cap: f32, np: usize, var: usize, rng: &mut Xoshiro256PlusPlus, log: bool, vacs: &[(usize, f32, Block, Vec<Pl>)]) {
        let h = crate::inst::SEP / 2.0 + 0.01;
        let l = inst.inner_l();
        let sets = self.n as f32;
        for b in blocks.iter().filter(|b| sets * b.w / (b.k as f32) < l * 1.003).take(4) {
            if self.src.iter().any(|o| o.0 == b.k && (o.1 - b.w).abs() < 1e-3) || !crate::compact::is_sym(inst, b) { continue; }
            self.src.push((b.k, b.w));
            let v = vacs.iter().find(|x| x.0 == b.k && (x.1 - b.w).abs() < 1e-3);
            let b = v.map_or(b, |x| &x.2); let v = v.map(|x| x.3.clone()).unwrap_or_default();
            let blk = self.blocks.len(); self.blocks.push(b.clone());
            let n0 = self.sides.len(); let mut new: Vec<Side> = vec![];
            let copies: Vec<Pl> = b.pls.iter().flat_map(|p| (-2..=(self.n / b.k) as i32 + 4).map(move |j| shift(p, j as f32 * b.w))).collect();
            let mut u: Vec<(f32, f32)> = vec![];
            for c in cuts(inst, b, self.n) { if u.iter().all(|o| (o.1 - c.1).abs() > 5.0 && (o.0 - c.0).abs() > 0.5) { u.push(c); } if u.len() >= np { break; } }
            for (len, x0) in u { for _ in 0..var {
                let (x0, x1) = (x0 - h, x0 - h + len);
                let mut v: Vec<Pl> = copies.iter().filter(|q| { let e = ext(inst, q); e.0 >= x0 + h - 2e-3 && e.1 <= x1 - h + 2e-3 }).copied().collect();
                let bias = rng.random_range(-0.3..0.3) * b.w;
                for t in 0..inst.pieces.len() {
                    for _ in inst.pieces[t].qty * self.n..v.iter().filter(|p| p.0 == t).count() {
                        let i = (0..v.len()).filter(|i| v[*i].0 == t).min_by(|i, j| { let f = |i: usize| { let e = ext(inst, &v[i]); (e.0 - x0 + bias).min(x1 - e.1) }; f(*i).total_cmp(&f(*j)) }).unwrap();
                        v.swap_remove(i);
                    }
                }
                let r: Vec<Pl> = v.iter().map(|p| turn(inst, p, 0.0)).collect();
                let (a, c) = (Self::side(inst, b, blk, &v, x0, cap, len / 2.0), Self::side(inst, b, blk, &r, -x1, cap, len / 2.0));
                if let (Some(a), Some(c)) = (a, c) { new.push(a); new.push(c); }
            } }
            if self.n % 2 == 0 { // the same end on both sides: every gain counts twice
                for s in [0.0, 0.5] {
                    let c = (s + (self.n / b.k) as f32) * b.w;
                    let mut per: Vec<Vec<(f32, Pl)>> = vec![vec![]; inst.pieces.len()];
                    for q in copies.iter().filter(|q| q.1.translation().0 < c) { per[q.0].push((ext(inst, q).0, *q)); }
                    for v in per.iter_mut() { v.sort_by(|a, b| b.0.total_cmp(&a.0)); }
                    let v: Vec<Pl> = per.iter().zip(&inst.pieces).flat_map(|(v, p)| v[..p.qty * self.n / 2].iter().map(|x| x.1)).collect();
                    let x = v.iter().map(|q| ext(inst, q).0).fold(f32::MAX, f32::min) - h;
                    if let Some(s) = Self::side(inst, b, blk, &v, x, cap, c - x) { new.push(s); }
                }
            }
            self.vac.push(v);
            for mut s in new { self.strip(inst, &mut s); self.add(s); }
            if log { eprintln!("  POOL k{} {:.1}: {} ends", b.k, b.w, self.sides.len() - n0); }
        }
        self.couple(inst);
    }
}

/// The same end with the pattern pieces of the next `by` mm released as well
fn deepen(inst: &Inst, s: &Side, b: &Block, by: f32) -> Option<Side> {
    let (wall, xc) = (s.wall(), s.xc + by);
    if xc > FAR * b.w - 1.0 { return None; }
    let all: Vec<Pl> = b.pls.iter().flat_map(|p| (-1..=(FAR as i32 + 3)).map(move |j| shift(p, j as f32 * b.w))).collect();
    let mut free: Vec<Pl> = s.e.pls[s.e.f..].to_vec();
    free.extend(all.iter().filter(|p| { let x = p.1.translation().0; x >= s.xc && x < xc }).map(|p| shift(p, -wall)));
    let lw = free.iter().map(|p| ext(inst, p).1).fold(0.0, f32::max) + 5.0;
    let fixed: Vec<Pl> = all.iter().filter(|p| p.1.translation().0 >= xc).map(|p| shift(p, -wall)).filter(|p| ext(inst, p).0 < lw).collect();
    Some(Side { e: End { f: fixed.len(), pls: [fixed, free].concat(), l: lw, left: true }, x0: wall, l0: lw, xc, ..s.clone() })
}

/// A finished end set against a refined version `nb` of its pattern: the free pieces stay, the pattern pieces move to their new places
fn carry(inst: &Inst, s: &Side, nb: &Block, blk: usize, n: usize, seed: u64, dl: Instant, hit: &AtomicBool) -> Result<Option<Side>> {
    let wall = s.wall();
    let new: Vec<Pl> = nb.pls.iter().flat_map(|p| (-1..=(FAR as i32 + 3)).map(move |j| shift(p, j as f32 * nb.w))).collect();
    let c: Vec<f32> = s.e.pls[..s.e.f].iter().map(|p| shift(p, wall)).flat_map(|a| new.iter().filter(move |b| b.0 == a.0 && (b.1.translation().1 - a.1.translation().1).abs() < 25.0 && (b.1.rotation() - a.1.rotation()).cos() > 0.985).map(move |b| b.1.translation().0 - a.1.translation().0).filter(|d| d.abs() < 80.0)).collect();
    let Some((m, dx)) = c.iter().map(|d| (c.iter().filter(|e| (**e - d).abs() < 12.0).count(), *d)).max_by_key(|x| x.0) else { return Ok(None) };
    if m * 3 < s.e.f { return Ok(None); }
    let mut near: Vec<f32> = c.iter().copied().filter(|e| (e - dx).abs() < 12.0).collect();
    near.sort_by(f32::total_cmp);
    let dx = near[near.len() / 2];
    // the pattern has to begin so that the end holds the same pieces as before
    let free = &s.e.pls[s.e.f..];
    let mut want = s.cnt[0].clone(); for p in free { want[p.0] -= 1; }
    let mut at: Vec<f32> = new.iter().map(|p| p.1.translation().0 - 0.01).filter(|x| (x - s.xc - dx).abs() < 80.0).collect();
    at.push(s.xc + dx);
    at.sort_by(|a, b| (a - s.xc - dx).abs().total_cmp(&(b - s.xc - dx).abs()));
    let count = |x: f32, c: f32| { let mut n = vec![0i32; inst.pieces.len()]; for p in &new { let t = p.1.translation().0; if t >= x && t < c { n[p.0] += 1; } } n };
    let Some(xc) = at.into_iter().find(|x| count(*x, FAR * nb.w) == want) else { return Ok(None) };
    let w1 = wall + dx;
    let lw = free.iter().map(|p| ext(inst, p).1).fold(0.0, f32::max) + 5.0;
    let fixed: Vec<Pl> = new.iter().filter(|p| p.1.translation().0 >= xc).map(|p| shift(p, -w1)).filter(|p| ext(inst, p).0 < lw).collect();
    if fixed.is_empty() { return Ok(None); }
    let e = End { f: fixed.len(), pls: [&fixed[..], free].concat(), l: lw, left: true };
    let mut cnt = [count(xc, FAR * nb.w), count(xc, (FAR + 0.5) * nb.w)];
    for v in cnt.iter_mut() { for p in free { v[p.0] += 1; } }
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let t = Instant::now();
    let r = crate::endlp::repair(inst, &e.pls, e.l, e.f, true, 6.0, 15, e.l + 15.0, 60.0, &|| Instant::now() >= dl || hit.load(Relaxed));
    if std::env::var("CMPLOG").is_ok() { eprintln!("  carry: {m} of {} fixed pieces found, dx {dx:.2}, begin {:.1} -> {xc:.1}, repair {:?} in {:.2}s", s.e.f, s.xc, r.as_ref().map(|r| r.1), t.elapsed().as_secs_f32()); }
    if let Some((p, more)) = r {
        let mut r = End { pls: p.iter().map(|p| shift(p, more)).collect(), l: lw + more, ..e };
        compact_end(inst, &mut r, 5.0, &|| Instant::now() >= dl);
        return Ok(Some(Side { e: r, x0: w1 - more, l0: lw + more, xc, blk, cnt, busy: 0, runs: 2, dry: 0, wide: s.wide, out: s.out.clone() }));
    }
    if std::env::var("CARRYSEP").is_err() { return Ok(None); }
    for more in [6.0] {
        let q = if more > 0.0 { stretch(&e, more, &mut rng) } else { e.pls.clone() };
        if let Some(mut r) = untangle(inst, n, &e, lw + more, &q, Kick::None, 2, 40, false, &mut rng, &Term(dl, hit))? {
            compact_end(inst, &mut r, 5.0, &|| Instant::now() >= dl);
            return Ok(Some(Side { e: r, x0: w1 - more, l0: lw + more, xc, blk, cnt, busy: 0, runs: 2, dry: 0, wide: s.wide, out: s.out.clone() }));
        }
    }
    Ok(None)
}

/// N+1 search on the two fabric ends of symmetric patterns; `pool` keeps the ends of earlier calls for the same `n`
pub fn caps_pool(inst: &Inst, blocks: &[Block], n: usize, th: usize, seed: u64, dl: Instant, log: bool, pool: &mut Pool) -> Result<Option<Vec<Pl>>> {
    let l = inst.inner_l();
    let env = |k: &str, d: f32| std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d);
    let (cap, np, var) = (env("CAPW", 0.9) * inst.dmax, env("NPLAN", 12.0) as usize, env("NVAR", 1.0) as usize);
    let (dryc, bonus, crowd) = (env("DRY", 20.0), env("BONUS", 45.0), env("CROWD", 30.0));
    let (wmax, wstep) = (env("WMAX", 2.0) as usize, env("WSTEP", 0.35));
    // share of the turns that pack an end anew / let two ends exchange pieces, their hopping time, turns without gain before that, mm a result may be longer
    let (rst, xfer, rsec, dryr, keep) = (env("RST", 0.0), env("XFER", 0.0), env("RSEC", 1.5), env("DRYR", 2.0) as usize, env("KEEP", 5.0));
    let sqall = env("SQALL", 0.0); // squeeze all fabrics that are at most this much longer than the shortest, from the beginning
    let hotf = env("HOT", 0.0); // the longer an end has not improved, the more length hopping may lose on the way
    let t0 = Instant::now();
    let slice = (dl - t0).mul_f32(env("SLICE", 0.12)).min(Duration::from_secs_f32(env("SLICEMAX", 4.0)));
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    if pool.n != n { *pool = Pool { n, ..Default::default() }; }
    // the best ends found so far are carried over to the new blocks first
    let old = pool.blocks.len();
    let mut top: Vec<usize> = vec![];
    { let mut c: Vec<(f32, usize, usize)> = pool.pairs.iter().map(|c| (pool.len(c), c.i, c.j)).collect(); c.sort_by(|a, b| a.0.total_cmp(&b.0));
      for x in c.iter().flat_map(|c| [c.1, c.2]) { if top.len() < env("NCARRY", 6.0) as usize && !top.contains(&x) && pool.sides[x].runs > 1 { top.push(x); } } }
    // holes of the new blocks that take more copies of small pieces
    let vacs: Vec<(usize, f32, Block, Vec<Pl>)> = if env("VAC", 0.0) > 0.0 {
        let new: Vec<&Block> = blocks.iter().filter(|b| n as f32 * b.w / (b.k as f32) < l * 1.003).take(4).filter(|b| pool.src.iter().all(|o| o.0 != b.k || (o.1 - b.w).abs() >= 1e-3) && crate::compact::is_sym(inst, b)).collect();
        let next = std::sync::atomic::AtomicUsize::new(0);
        crate::par(th.min(new.len().max(1)), |_| { let mut r = vec![]; while let Some(b) = new.get(next.fetch_add(1, Relaxed)) { let (c, v) = vacancies(inst, b, n, seed, env("VAC", 0.0), env("VACSEC", 1.0), env("VACLP", 0.0) > 0.0); r.push((b.k, b.w, c, v)); } r }).into_iter().flatten().collect()
    } else { vec![] };
    if log { for v in &vacs { eprintln!("  holes of k{} {:.1} ({:+.2}) after {:.2}s: {:?}", v.0, v.1, v.2.w - v.1, t0.elapsed().as_secs_f32(), (0..inst.pieces.len()).filter(|t| v.3.iter().any(|p| p.0 == *t)).map(|t| (t, inst.pieces[t].qty, v.3.iter().filter(|p| p.0 == t).count())).collect::<Vec<_>>()); } }
    pool.fill(inst, blocks, cap, np, var, &mut rng, log, &vacs);
    let jobs: Vec<(usize, usize)> = (old..pool.blocks.len()).take(2).flat_map(|b| top.iter().map(move |x| (*x, b))).collect();
    let next = std::sync::atomic::AtomicUsize::new(0);
    if pool.pairs.is_empty() { return Ok(None); }
    for s in pool.sides.iter_mut() { s.busy = 0; s.dry = 0; }
    pool.tested = f32::MAX;
    pool.tried.clear(); let total = (dl - Instant::now()).as_secs_f32();
    pool.sheet = (0, f32::MAX, if pool.sheet.2 > 0.0 { pool.sheet.2 } else { env("SQ", 30.0) }, pool.sheet.3);
    if log { eprintln!("  {} ends, {} pairs ({} with the same end twice), shortest over {:.1}", pool.sides.len(), pool.pairs.len(), pool.pairs.iter().filter(|c| c.i == c.j).count(), pool.length() - l); }
    let lock = std::sync::Mutex::new(std::mem::take(pool));
    let hit = AtomicBool::new(false);
    let r: Vec<Option<Vec<Pl>>> = crate::par(th, |i| {
        let mut round = 0u64;
        while Instant::now() < dl && !hit.load(Relaxed) {
            let k = next.fetch_add(1, Relaxed);
            let Some(&(x, b)) = jobs.get(k) else { break };
            let (s, nb) = { let g = lock.lock().unwrap(); (g.sides[x].clone(), g.blocks[b].clone()) };
            // a better block differs from the old one in a few places only: the end keeps the old pattern up to a seam where both agree
            let ob = lock.lock().unwrap().blocks[s.blk].clone();
            let tc = Instant::now();
            let mut r: Option<Side> = None; let mut fits = 0;
            for j in 0..12 {
                if Instant::now() >= dl || hit.load(Relaxed) { break; }
                let Some(d) = (if j == 0 { Some(s.clone()) } else { deepen(inst, &s, &ob, j as f32 * 0.1 * ob.w) }) else { break };
                if let Some(q) = carry(inst, &d, &nb, b, n, seed + k as u64, dl, &hit).ok()? { fits += 1; if r.as_ref().is_none_or(|o| q.wall() > o.wall()) { r = Some(q); } }
            }
            if log { eprintln!("  carry of end {x}: {fits} seams fit in {:.2}s", tc.elapsed().as_secs_f32()); }
            let mut g = lock.lock().unwrap();
            let msg = match &r { Some(q) => format!("wall {:.1} -> {:.1}", s.wall(), q.wall()), None => "failed".into() };
            if let Some(q) = r { g.sides.push(q); g.couple(inst); }
            if log { eprintln!("  {:.1}s CARRY end {x} to block {b}: {msg} -> over {:.1}", t0.elapsed().as_secs_f32(), g.length() - l); }
        }
        while Instant::now() < dl && !hit.load(Relaxed) {
            // all pieces of a short fabric and its wall move together, on the original outlines: the shortest one first; other pairs of ends
            // that are nearly as short in the last part, and with all threads when there is time for one squeeze only
            let job = { let mut g = lock.lock().unwrap(); let left = (dl - Instant::now()).as_secs_f32();
                let (best, last) = (g.length() - l, left < 1.6 * g.sqsec);
                if best > 0.0 && best < g.sheet.2 + 1.0 && g.sheet.0 < if last { th } else if sqall > 0.0 { (2 * th / 3).max(1) } else { (th / 3).max(1) } && left > 0.3 * g.sqsec {
                    let mut c: Vec<(f32, usize)> = g.pairs.iter().enumerate().map(|(x, c)| (g.len(c) - l, x)).filter(|c| c.0 < best + if sqall > 0.0 { sqall } else if left < 0.4 * total { 6.0 } else { 0.01 } && c.0 < g.sheet.2 + 1.0).collect();
                    c.sort_by(|a, b| a.0.total_cmp(&b.0));
                    let c = c.into_iter().find(|(o, x)| { let c = &g.pairs[*x]; g.tried.iter().all(|t| (t.0, t.1) != (c.i.min(c.j), c.i.max(c.j)) || *o < t.2 - 0.7) });
                    c.map(|(over, x)| { let c = &g.pairs[x]; let (t, q) = ((c.i.min(c.j), c.i.max(c.j), over), g.layout(inst, c)); g.sheet.0 += 1; g.tried.push(t); (q, over) })
                } else { None } };
            if let Some((q, over)) = job {
                if let Ok(f) = std::env::var("SQDUMP") { // dev: the shortest fabrics of this moment
                    let g = lock.lock().unwrap();
                    let mut c: Vec<&Couple> = g.pairs.iter().collect(); c.sort_by(|a, b| g.len(a).total_cmp(&g.len(b)));
                    let v: Vec<_> = c.iter().take(8).map(|c| serde_json::json!({"over": g.len(c) - l, "i": c.i, "j": c.j, "pls": g.layout(inst, c).iter().map(|(i, d)| (*i, d.rotation(), d.translation().0, d.translation().1)).collect::<Vec<_>>()})).collect();
                    let _ = std::fs::write(&f, serde_json::json!({"n": n, "l": l, "sheets": v}).to_string());
                }
                let t = Instant::now();
                let stop = || hit.load(Relaxed) || Instant::now() >= dl;
                let mut sh = crate::compact::Sheet::new(inst, &q, l + over, true, 0.1, seed + round, 0.02);
                sh.shrink(l, 8.0, 0.1, &stop);
                let sec = t.elapsed().as_secs_f32();
                if sh.len() - l < 0.8 { for _ in 0..8 { if stop() || sh.len() <= l { break; } sh.jig(l, 4.0, 0.1, &stop); } } // random pushes give a few tenths of a millimetre
                let (p, w) = (sh.layout(&q), sh.len());
                let done = Instant::now() < dl && !hit.load(Relaxed);
                let mut g = lock.lock().unwrap();
                g.sheet.0 -= 1; if done { g.sqsec = g.sqsec.max(sec); }
                if done && w > l { g.sheet.3 = g.sheet.3.max(l + over - w); g.sheet.2 = (1.5 * g.sheet.3).max(8.0); } // not worth another try before the ends are about this close
                drop(g);
                let ok = w <= l && inst.export(&inst.shapes(&p)).0 >= n;
                if log { eprintln!("  {:.1}s SQUEEZE over {over:.1} -> {:.1} in {:.1}s {}", t0.elapsed().as_secs_f32(), w - l, t.elapsed().as_secs_f32(), if ok { "valid" } else if w <= l { "NOT VALID" } else { "" }); }
                if ok { hit.store(true, Relaxed); return Some(p); }
                continue;
            }
            round += 1;
            // ends that hopping does not improve any more: pack one of them anew, or let the two ends of a short fabric exchange pieces
            if rst + xfer > 0.0 {
                let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed * 7919 + 100_000 * i as u64 + round);
                let u: f32 = rng.random();
                let pick = if u >= rst + xfer { None } else { let g = lock.lock().unwrap();
                    g.pairs.iter().filter(|c| [c.i, c.j].iter().all(|x| g.sides[*x].runs > 2)).map(|c| (g.len(c) - 5.0 * rng.random::<f32>().max(1e-6).ln(), c)).min_by(|a, b| a.0.total_cmp(&b.0))
                        .filter(|(_, c)| g.sides[c.i].dry + g.sides[c.j].dry >= dryr).map(|(_, c)| (c.i, c.j, g.sides[c.i].clone(), g.sides[c.j].clone())) };
                if let Some((x, y, a, b)) = pick {
                    let sd = rng.random::<u64>(); let t = Instant::now();
                    let new: Vec<Side> = if u < rst {
                        let (o, s) = if rng.random_bool(0.5) { (x, a) } else { (y, b) };
                        let r = restart(inst, n, &s.e, sd, rsec, dl, &hit).ok()?;
                        if log { eprintln!("  {:.1}s RESTART end {o}: wall {:.1} -> {:.1} in {:.1}s", t0.elapsed().as_secs_f32(), s.wall(), r.as_ref().map_or(-1.0, |e| s.x0 + s.l0 - e.l), t.elapsed().as_secs_f32()); }
                        r.filter(|e| e.l < s.e.l + keep).map(|e| Side { e, busy: 0, runs: 3, dry: 0, ..s.clone() }).into_iter().collect()
                    } else {
                        let r = trade(inst, n, &a.e, &b.e, sd, rsec, dl, &hit).ok()?;
                        if log { eprintln!("  {:.1}s TRADE ends {x} {y}: {:?} in {:.1}s", t0.elapsed().as_secs_f32(), r.as_ref().map(|r| (r.2, r.3, r.0.l + r.1.l - a.e.l - b.e.l)), t.elapsed().as_secs_f32()); }
                        r.filter(|r| r.0.l + r.1.l < a.e.l + b.e.l + keep).map(|(p, q, t, u)| {
                            let side = |e: End, s: &Side, m: i32| { let mut c = s.cnt.clone(); for c in c.iter_mut() { c[t] -= m; if let Some(u) = u { c[u] += m; } } Side { e, cnt: c, busy: 0, runs: 3, dry: 0, ..s.clone() } };
                            vec![side(p, &a, 1), side(q, &b, -1)]
                        }).unwrap_or_default()
                    };
                    if !new.is_empty() {
                        let mut g = lock.lock().unwrap(); let o = g.length();
                        for s in new { // at most four ends with the same pieces
                            let mut v: Vec<usize> = (0..g.sides.len()).filter(|x| g.sides[*x].blk == s.blk && g.sides[*x].cnt == s.cnt && (g.sides[*x].x0 - s.x0).abs() < 2.0 * g.blocks[s.blk].w).collect();
                            v.sort_by(|a, b| g.sides[*a].wall().total_cmp(&g.sides[*b].wall()));
                            if v.len() < 4 { g.sides.push(s); } else if let Some(x) = v.into_iter().find(|x| g.sides[*x].busy == 0 && g.sides[*x].wall() < s.wall()) { g.sides[x] = s; }
                        }
                        g.couple(inst);
                        if log && g.length() < o { eprintln!("  {:.1}s {} -> over {:.1}", t0.elapsed().as_secs_f32(), if u < rst { "restart wins" } else { "trade wins" }, g.length() - l); }
                    }
                    continue;
                }
            }
            let (x, e, dry, kind) = {
                let mut g = lock.lock().unwrap();
                // least remaining length first, with a handicap for ends without recent gains and the usual first gains assumed for ends not searched yet
                let f = |c: &Couple, x: usize| { let r = |s: &Side| match s.runs { 0 => 1.0, 1 => 0.4, _ => 0.0 }; let s = &g.sides[x];
                    g.len(c) + dryc * s.dry as f32 + 0.1 * s.runs as f32 - bonus * (r(&g.sides[c.i]) + r(&g.sides[c.j])) + crowd * s.busy as f32 };
                let Some((_, x)) = g.pairs.iter().flat_map(|c| [(f(c, c.i), c.i), (f(c, c.j), c.j)]).filter(|(_, x)| g.sides[*x].busy == 0 || crowd > 0.0 && g.sides[*x].busy < 3 && g.sides[*x].runs > 1).min_by(|a, b| a.0.total_cmp(&b.0)) else { drop(g); std::thread::sleep(Duration::from_millis(5)); continue };
                // an end that does not get shorter any more: release more of the pattern
                if g.sides[x].busy == 0 && g.sides[x].dry >= 2 && g.sides[x].wide < wmax {
                    if let Some(mut d) = deepen(inst, &g.sides[x], &g.blocks[g.sides[x].blk], wstep * inst.dmax) { d.wide += 1; d.dry = 1; let any = g.strip(inst, &mut d); g.sides[x] = d; if any { g.couple(inst); } }
                }
                let s = &mut g.sides[x];
                s.busy += 1; s.runs += 1;
                (x, s.e.clone(), s.dry, if s.runs == 1 { 2 } else if s.runs == 2 || s.dry % 4 == 3 { 0 } else { 1 })
            };
            let (sd, end) = (seed * 1000 + 100 * i as u64 + round, (Instant::now() + slice).min(dl));
            let l1 = e.l;
            let e = if kind == 2 { let mut e = e; compact_end(inst, &mut e, 5.0, &|| Instant::now() >= end); e } else if kind == 1 { hop_at(inst, n, e, sd, if hotf > 0.0 { (end + slice * (dry.min(2) as u32)).min(dl) } else { end }, &hit, 1.0 + hotf * dry.min(5) as f32).ok()? } else { squeeze(inst, n, e, sd, 99, end, &hit).ok()? };
            let mut g = lock.lock().unwrap();
            let s = &mut g.sides[x];
            s.busy -= 1;
            let gain = s.e.l - e.l;
            if gain > 0.3 || kind == 2 { s.dry = 0; } else { s.dry += 1; }
            if gain > 0.0 { s.e = e; }
            let over = g.length() - l;
            if log { eprintln!("  {:.1}s end {x} run {} kind {kind}: -{:.1} (kept {:.1}) -> over {over:.1}", t0.elapsed().as_secs_f32(), g.sides[x].runs, l1 - g.sides[x].e.l, gain.max(0.0)); }
            let near = env("NEAR", 6.0);
            if over <= near && (over <= 0.0 || over < g.tested - 0.05) {
                g.tested = over;
                let c = g.pairs.iter().min_by(|a, b| g.len(a).total_cmp(&g.len(b))).unwrap();
                let q = if over <= 0.0 { g.layout(inst, c) } else { // nearly there: one more period of the pattern beside each end gives way
                    let (a, b, base) = (g.sides[c.i].clone(), g.sides[c.j].clone(), c.base); let bl = g.blocks[a.blk].clone(); let vac = g.vac[a.blk].clone();
                    drop(g);
                    let deep = |s: &Side| deepen(inst, s, &bl, bl.w).map(|mut d| { compact_end(inst, &mut d.e, 3.0, &|| hit.load(Relaxed) || Instant::now() >= dl); d });
                    let (Some(a), Some(b)) = (deep(&a), deep(&b)) else { continue };
                    let len = base - a.wall() - b.wall();
                    if log { eprintln!("  {:.1}s NEAR over {over:.2} -> {:.2}", t0.elapsed().as_secs_f32(), len - l); }
                    if len > l { // go on from the shorter ends
                        let mut g = lock.lock().unwrap();
                        let new = [a, b].map(|s| Side { busy: 0, dry: 0, wide: wmax, ..s });
                        g.sides.extend(new); g.couple(inst); g.tested = g.length() - l;
                        continue;
                    }
                    let p = Pool { n, blocks: vec![bl], vac: vec![vac], sides: vec![Side { blk: 0, ..a }, Side { blk: 0, ..b }], pairs: vec![], ..Default::default() };
                    let q = p.layout(inst, &Couple { i: 0, j: 1, base });
                    g = lock.lock().unwrap(); q
                };
                drop(g);
                if inst.pieces.iter().enumerate().any(|(t, p)| q.iter().filter(|x| x.0 == t).count() < p.qty * n) { continue; } // holes of the pattern ran out
                if let Some(p) = attempt(inst, n, &q, &[], 1, seed, dl.max(Instant::now() + Duration::from_secs(1)), Disrupt::Lns).ok()? { hit.store(true, Relaxed); return Some(p); }
                if log { eprintln!("  layout did not separate"); }
            }
        }
        None
    });
    *pool = lock.into_inner().unwrap();
    if log && std::env::var("DEEP").is_ok() {
        let mut c: Vec<(f32, usize, usize)> = pool.pairs.iter().map(|c| (pool.len(c), c.i, c.j)).collect(); c.sort_by(|a, b| a.0.total_cmp(&b.0));
        for x in c.iter().take(2).flat_map(|c| [c.1, c.2]) { let s = &pool.sides[x]; let b = &pool.blocks[s.blk]; for by in [0.0, 0.5, 1.0, 1.5] { if let Some(d) = deepen(inst, s, b, by * b.w) {
            for tr in [3.0, 8.0] { let t = Instant::now(); let mut e = d.e.clone(); compact_end(inst, &mut e, tr, &|| false); eprintln!("DEEPEN end {x} by {by} periods, {} free pieces, trust {tr}: gain {:.2} mm in {:.2}s", e.pls.len() - e.f, d.e.l - e.l, t.elapsed().as_secs_f32()); }
        } } }
    }
    if log { let c = pool.pairs.iter().min_by(|a, b| pool.len(a).total_cmp(&pool.len(b))).unwrap(); let s = &pool.sides[c.i]; let b = &pool.blocks[s.blk]; eprintln!("  COST {:.1} pair {} {}", pool.len(c) - n as f32 * b.w / b.k as f32, c.i, c.j); }
    Ok(r.into_iter().flatten().next())
}

/// Dev mode: whole-sheet squeeze of recorded layouts. SQV: variants "tolerance:first trust region:last trust region:random pushes:push size:which sheet:corner filling"
pub fn dev_sq(file: &str, dump: &str, time: f32, seed: u64, th: usize) -> Result<()> {
    #[derive(serde::Deserialize)] struct S { over: f32, pls: Vec<(usize, f32, f32, f32)> }
    #[derive(serde::Deserialize)] struct D { n: usize, l: f32, sheets: Vec<S> }
    let inst = Inst::load(file)?;
    let d: D = serde_json::from_str(&std::fs::read_to_string(dump)?)?;
    let v = std::env::var("SQV").unwrap_or("1e-3:4:.03:0:2:0".into());
    let v: Vec<Vec<f64>> = v.split(',').map(|x| x.split(':').map(|x| x.parse().unwrap()).collect()).collect();
    let next = std::sync::atomic::AtomicUsize::new(0);
    crate::par(th, |_| while let Some(v) = v.get(next.fetch_add(1, Relaxed)) {
        let Some(s) = d.sheets.get(v[5] as usize) else { continue };
        let pls: Vec<Pl> = s.pls.iter().map(|(i, r, x, y)| (*i, DTransformation::new(*r, (*x, *y)))).collect();
        let t = Instant::now(); let stop = || t.elapsed().as_secs_f32() > time;
        let mut q = crate::compact::Sheet::new(&inst, &pls, d.l + s.over, true, v[0], seed, *v.get(6).unwrap_or(&0.0));
        q.shrink(0.0, v[1], v[2], &stop);
        let (a, ta, la) = (q.len(), t.elapsed().as_secs_f32(), q.lps);
        let (mut up, mut hist) = (0, vec![]);
        for r in 0..v[3] as usize { if stop() { break; } if q.jig(0.0, v[4], v[2], &stop) { up += 1; } if (r + 1) % 4 == 0 { hist.push(format!("{:.1}@{:.0}s", d.l + s.over - q.len(), t.elapsed().as_secs_f32())); } }
        let n = inst.export(&inst.shapes(&q.layout(&pls))).0;
        println!("SQ {} v {v:?} pieces {} over {:.1} gain {:.2} in {ta:.2}s ({la} programmes); pushes {up} better, gain {:.2} after {:.1}s {} -> over {:.2} sets {n}/{}", dump.rsplit(['/', '\\']).next().unwrap(), pls.len(), s.over, d.l + s.over - a, d.l + s.over - q.len(), t.elapsed().as_secs_f32(), hist.join(" "), q.len() - d.l, d.n);
    });
    std::process::exit(0)
}
