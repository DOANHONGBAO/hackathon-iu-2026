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

pub fn load_blocks(f: &str) -> Result<Vec<Block>> {
    #[derive(serde::Deserialize)] struct B { k: usize, w: f32, pls: Vec<(usize, f32, f32, f32)> }
    let v: Vec<B> = serde_json::from_str(&std::fs::read_to_string(f)?)?;
    Ok(v.into_iter().map(|b| Block { k: b.k, w: b.w, pls: b.pls.into_iter().map(|(i, r, x, y)| (i, DTransformation::new(r, (x, y)))).collect() }).collect())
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
    let b = blocks[0].clone();
    let per_set = inst.pieces.iter().map(|p| p.qty).sum::<usize>();
    let l0 = inst.l;
    for mg in margins.split(',') {
        let mg: f64 = mg.parse()?;
        // number of sets: what the block density promises on the real fabric
        let n = (l0 / (b.w as f64 / b.k as f64)) as usize;
        inst.l = n as f64 * b.w as f64 / b.k as f64 * (1.0 + mg / 100.0);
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
fn cuts(inst: &Inst, b: &Block, n: usize) -> Vec<(f32, f32)> {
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
/// `rough`: return the least overlapping layout when they all fail. `aim`: contact-force weights of the free pieces
fn untangle(inst: &Inst, n: usize, c: &End, l: f32, pls: &[Pl], first: Kick, tries: usize, patience: usize, rough: bool, aim: Option<&[f64]>, rng: &mut Xoshiro256PlusPlus, term: &Term) -> Result<Option<End>> {
    use sparrow::util::terminator::Terminator;
    let fr = pls[..c.f].to_vec();
    let mut sep = sep_for(inst, n, c.f, l, pls, rng)?;
    sep.config.iter_no_imprv_limit = patience;
    let at = aim.and_then(|w| { // keys of placed_items stay in insertion order of `pls`
        let sum: f64 = w.iter().sum();
        if sum <= 0.0 { return None; }
        let mut u = rng.random::<f64>() * sum;
        let i = w.iter().position(|w| { u -= w; u < 0.0 })?;
        sep.prob.layout().placed_items().keys().nth(c.f + i)
    });
    match first {
        Kick::None => {}
        Kick::Cluster => lns_at(inst, &mut sep, at),
        Kick::Swap => disrupt_solution(&mut sep, &DEFAULT_SPARROW_CONFIG.expl_cfg),
        Kick::Flip => flip_free(inst, &mut sep, at),
        Kick::Exch => exchange_free(inst, &mut sep, at),
    }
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
        if let Some(e) = untangle(inst, n, &best, best.l - d, &mv, Kick::None, tries, t[3] as usize, false, None, &mut rng, &term)? { best = e; step = (step * 1.3).min(12.0); bad = 0; } else {
            step = (step * 0.5).max(min_step); bad += 1;
            if lp_l - best.l > 0.5 { let l = best.l; lp(&mut best); lp_l = best.l; if l - best.l > 0.5 { bad = 0; } }
        }
    }
    Ok(best)
}

/// Basin hopping for one end: widen it a little, re-place a cluster or swap two pieces, separate, compact all its pieces together
fn hop(inst: &Inst, n: usize, start: End, seed: u64, dl: Instant, hit: &AtomicBool) -> Result<End> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let term = Term(dl, hit);
    let stop = || hit.load(Relaxed) || Instant::now() >= dl;
    let opt = sparrow::sample::opt();
    let def_tuneh = if opt && !inst.rots.is_empty() { "10,1,1,15,10,15,14" } else { "10,1,1,15,5,15,8" };
    let t: Vec<f32> = std::env::var("TUNEH").unwrap_or(def_tuneh.into()).split(',').map(|x| x.parse().unwrap()).collect(); // widest, tries, temperature mm, patience, repair steps, longest layout and deepest overlap worth repairing
    let mut best = start.clone();
    let mut cur = start;
    let def_kicks = if opt && inst.rots.is_empty() { "0.35,0.25,0.0" } else { "0.3,0.2,0.15" };
    let km: Vec<f32> = std::env::var("KICKS").unwrap_or(def_kicks.into()).split(',').map(|x| x.parse().unwrap()).collect(); // share of flips, exchanges, swaps; the rest reinserts a cluster
    let (mut nh, mut ok, mut up, t0) = (0, 0, 0, Instant::now());
    let (mut tries, mut good, mut won) = ([0; 5], [0; 5], [0; 5]);
    let (mut ts, mut tr, mut tc) = (0f32, 0f32, 0f32);
    // Under --opt, aim 90% of kicks at pieces carrying contact force from the moving wall
    // (2-DOF Lp2 on 45° and 3-DOF Lp on free). On free rotation, drop unguided Swap and exit
    // stagnant ends after 16 dry hops (proven -8.7 mm, 13W/2L on 24 controlled cases).
    let guide: f64 = if opt { std::env::var("GUIDE").ok().and_then(|v| v.parse().ok()).unwrap_or(0.9) } else { 0.0 };
    let def_calm = if opt && inst.rots.is_empty() { 16 } else { usize::MAX };
    let calm: usize = if opt { std::env::var("CALM").ok().and_then(|v| v.parse().ok()).unwrap_or(def_calm) } else { usize::MAX };
    let push = |e: &End| if opt && guide > 0.0 {
        crate::endlp::forces(inst, &e.pls, e.l, e.f, e.left).filter(|f| f.iter().sum::<f64>() > 0.1)
    } else { None };
    let mut aim = push(&cur);
    let mut last = 0usize;
    while !stop() && nh - last < calm {
        nh += 1;
        let d = rng.random_range(0.0..t[0]);
        let p = stretch(&cur, d, &mut rng);
        let u: f32 = rng.random();
        let kick = if u < km[0] { Kick::Flip } else if u < km[0] + km[1] { Kick::Exch } else if u < km[0] + km[1] + km[2] { Kick::Swap } else { Kick::Cluster };
        let ki = kick as usize; tries[ki] += 1;

        let a = Instant::now();
        let g = if opt { aim.as_deref().filter(|_| rng.random_bool(guide)) } else { None };
        let e = untangle(inst, n, &cur, cur.l + d, &p, kick, t[1] as usize, t[3] as usize, true, g, &mut rng, &term)?;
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
        if e.l < best.l - 0.05 { last = nh; }
        if e.l < best.l - 0.01 { up += 1; won[ki] += 1; best = e.clone(); }
        if e.l < cur.l - t[2] * rng.random::<f32>().ln() {
            cur = e;
            if cur.l > best.l + 4.0 * t[2] { cur = best.clone(); }
            aim = push(&cur);
        }
    }
    if std::env::var("CMPLOG").is_ok() { eprintln!("HOPS {nh} separated {ok} better {up} KICKS {tries:?} {good:?} {won:?} secs separation {ts:.1} repair {tr:.1} compaction {tc:.1} in {:.1}s", t0.elapsed().as_secs_f32()); }
    Ok(best)
}

#[derive(Clone, Copy, PartialEq)]
enum Kick { None, Cluster, Swap, Flip, Exch }

/// All pieces of the end and its wall move together
fn compact_end(inst: &Inst, c: &mut End, tr: f64, stop: &dyn Fn() -> bool) {
    let (p, d) = crate::endlp::shorten(inst, &c.pls, c.l, c.f, c.left, tr, 14, stop);
    if d > 0.0 { c.pls = if c.left { p.iter().map(|p| shift(p, -d)).collect() } else { p }; c.l -= d; }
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
        if let Some(e) = untangle(inst, n, to, l + more, &q, Kick::None, 2, 40, false, None, &mut rng, &Term(dl, hit))? { return Ok(Some(e)); }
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
struct Side { e: End, /** pattern coordinate of the wall when the end was `l0` long */ x0: f32, l0: f32, xc: f32, blk: usize, /** pieces per type left of the centres C0 and C1 */ cnt: [Vec<i32>; 2], busy: usize, runs: usize, dry: usize, /** how often the free zone was widened */ wide: usize }
impl Side { fn wall(&self) -> f32 { self.x0 + self.l0 - self.e.l } }

/// Ends `i` and `j` of the same pattern; the fabric is `base` - wall(i) - wall(j) long
struct Couple { i: usize, j: usize, base: f32 }

#[derive(Default)]
pub struct Pool { n: usize, blocks: Vec<Block>, sides: Vec<Side>, pairs: Vec<Couple>, /** mm too long at the last try with wider ends */ tested: f32, /** whole-sheet squeeze: running, unused, start when at most this much too long, best gain */ sheet: (usize, f32, f32, f32),
    /** squeezed pairs of ends and how much too long they were before */ tried: Vec<(usize, usize, f32)>, /** longest squeeze so far, s */ sqsec: f32 }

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
        Some(Side { e: End { f: fixed.len(), pls: [fixed, free].concat(), l: lw, left: true }, x0: x, l0: lw, xc, blk, cnt, busy: 0, runs: 0, dry: 0, wide: 0 })
    }

    /// The `m` shortest layouts of `n` sets from different pairs of ends, pressed uniformly
    /// to fit the fabric length: every set is already placed with small overlaps.
    pub fn pressed(&self, inst: &Inst, m: usize) -> Vec<Vec<Pl>> {
        let l = inst.inner_l();
        let mut o: Vec<&Couple> = self.pairs.iter().collect();
        o.sort_by(|a, b| self.len(a).total_cmp(&self.len(b)));
        o.into_iter().take(m).map(|c| {
            let f = (l / self.len(c)).min(1.0);
            self.layout(inst, c).iter().map(|p| {
                let (x, y) = p.1.translation();
                clamp(inst, (p.0, DTransformation::new(p.1.rotation(), (x * f, y))), l)
            }).collect()
        }).collect()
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
                    if d % q != 0 || m.is_some_and(|m| m != d / q) { ok = false; break; }
                    m = Some(d / q);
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
        v
    }

    /// New candidates from the blocks; the pieces that leave are chosen in `var` ways
    fn fill(&mut self, inst: &Inst, blocks: &[Block], cap: f32, np: usize, var: usize, rng: &mut Xoshiro256PlusPlus, log: bool) {
        let h = crate::inst::SEP / 2.0 + 0.01;
        let l = inst.inner_l();
        let sets = self.n as f32;
        let pick: Vec<&Block> = if sparrow::sample::opt() {
            // Pick the 3 densest symmetric blocks plus up to 2 with the shortest raw cut length
            // (and an alt-k block if absent), since cut alignment often matters more than 0.1% density.
            let fits: Vec<&Block> = blocks.iter()
                .filter(|b| sets * b.w / (b.k as f32) < l * 1.0035 && crate::compact::is_sym(inst, b))
                .collect();
            let mut chosen: Vec<usize> = (0..fits.len().min(3)).collect();
            if fits.len() > 3 {
                let mut rest: Vec<(f32, usize)> = (3..fits.len())
                    .filter_map(|idx| cuts(inst, fits[idx], self.n).first().map(|c| (c.0, idx)))
                    .collect();
                rest.sort_by(|a, b| a.0.total_cmp(&b.0));
                for &(_, idx) in rest.iter().take(2) {
                    chosen.push(idx);
                }
                if let Some(&(_, alt_idx)) = rest.iter().find(|&&(_, idx)| chosen.iter().all(|&c| fits[c].k != fits[idx].k)) {
                    if !chosen.contains(&alt_idx) {
                        chosen.push(alt_idx);
                    }
                }
            }
            chosen.into_iter().map(|i| fits[i]).collect()
        } else {
            blocks.iter().filter(|b| sets * b.w / (b.k as f32) < l * 1.003).take(4).collect()
        };
        for b in pick {
            if self.blocks.iter().any(|o| o.k == b.k && (o.w - b.w).abs() < 1e-3) || !crate::compact::is_sym(inst, b) { continue; }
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
            if self.n % 2 == 0 || (sparrow::sample::opt() && inst.pieces.iter().all(|p| (self.n * p.qty) % 2 == 0)) { // the same end on both sides: every gain counts twice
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
            for s in new { self.add(s); }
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
        return Ok(Some(Side { e: r, x0: w1 - more, l0: lw + more, xc, blk, cnt, busy: 0, runs: 2, dry: 0, wide: s.wide }));
    }
    if std::env::var("CARRYSEP").is_err() { return Ok(None); }
    for more in [6.0] {
        let q = if more > 0.0 { stretch(&e, more, &mut rng) } else { e.pls.clone() };
        if let Some(mut r) = untangle(inst, n, &e, lw + more, &q, Kick::None, 2, 40, false, None, &mut rng, &Term(dl, hit))? {
            compact_end(inst, &mut r, 5.0, &|| Instant::now() >= dl);
            return Ok(Some(Side { e: r, x0: w1 - more, l0: lw + more, xc, blk, cnt, busy: 0, runs: 2, dry: 0, wide: s.wide }));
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
    let wmax_def = if sparrow::sample::opt() { 3.0 } else { 2.0 };
    let (wmax, wstep) = (env("WMAX", wmax_def) as usize, env("WSTEP", 0.35));
    let t0 = Instant::now();
    let slice = (dl - t0).mul_f32(env("SLICE", 0.12)).min(Duration::from_secs_f32(env("SLICEMAX", 4.0)));
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    if pool.n != n { *pool = Pool { n, ..Default::default() }; }
    // the best ends found so far are carried over to the new blocks first
    let old = pool.blocks.len();
    let mut top: Vec<usize> = vec![];
    { let mut c: Vec<(f32, usize, usize)> = pool.pairs.iter().map(|c| (pool.len(c), c.i, c.j)).collect(); c.sort_by(|a, b| a.0.total_cmp(&b.0));
      for x in c.iter().flat_map(|c| [c.1, c.2]) { if top.len() < env("NCARRY", 6.0) as usize && !top.contains(&x) && pool.sides[x].runs > 1 { top.push(x); } } }
    pool.fill(inst, blocks, cap, np, var, &mut rng, log);
    let jobs: Vec<(usize, usize)> = (old..pool.blocks.len()).take(2).flat_map(|b| top.iter().map(move |x| (*x, b))).collect();
    let next = std::sync::atomic::AtomicUsize::new(0);
    if pool.pairs.is_empty() { return Ok(None); }
    for s in pool.sides.iter_mut() { s.busy = 0; s.dry = 0; }
    pool.tested = f32::MAX;
    pool.tried.clear();
    let total = (dl - Instant::now()).as_secs_f32();
    let sq_init = env("SQ", if sparrow::sample::opt() && !inst.rots.is_empty() { 36.0 } else { 30.0 });
    if sparrow::sample::opt() && pool.blocks.len() > old {
        pool.sheet.2 = pool.sheet.2.max(sq_init);
    }
    pool.sheet = (0, f32::MAX, if pool.sheet.2 > 0.0 { pool.sheet.2 } else { sq_init }, pool.sheet.3);
    if log { eprintln!("  {} ends, {} pairs ({} with the same end twice), shortest over {:.1}", pool.sides.len(), pool.pairs.len(), pool.pairs.iter().filter(|c| c.i == c.j).count(), pool.length() - l); }
    let lock = std::sync::Mutex::new(std::mem::take(pool));
    let hit = AtomicBool::new(false);
    let late_probed = AtomicBool::new(false);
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
                let opt = sparrow::sample::opt();
                let free_opt = opt && inst.rots.is_empty();
                let late_sq = opt && !late_probed.load(Relaxed) && (!free_opt || left > 4.0) && (left < 0.28 * total || left < (2.5 * g.sqsec).max(3.5));
                let sq_lim = if late_sq { (g.sheet.2 + 1.0).max(48.0) } else { g.sheet.2 + 1.0 };
                let min_left = if free_opt { (0.5 * g.sqsec).max(2.0) } else { 0.3 * g.sqsec };
                if best > 0.0 && best < sq_lim && g.sheet.0 < if last { th } else { (th / 3).max(1) } && left > min_left {
                    let mut c: Vec<(f32, usize)> = g.pairs.iter().enumerate().map(|(x, c)| (g.len(c) - l, x)).filter(|c| c.0 < best + if left < 0.4 * total { 6.0 } else { 0.01 } && c.0 < sq_lim).collect();
                    c.sort_by(|a, b| a.0.total_cmp(&b.0));
                    let c = c.into_iter().find(|(o, x)| { let c = &g.pairs[*x]; g.tried.iter().all(|t| (t.0, t.1) != (c.i.min(c.j), c.i.max(c.j)) || *o < t.2 - 0.7) });
                    c.map(|(over, x)| {
                        if over >= g.sheet.2 + 1.0 { late_probed.store(true, Relaxed); }
                        let c = &g.pairs[x]; let (t, q) = ((c.i.min(c.j), c.i.max(c.j), over), g.layout(inst, c)); g.sheet.0 += 1; g.tried.push(t); (q, over)
                    })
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
                let sq_ltol = if sparrow::sample::opt() { 0.08 } else { 0.1 };
                let sq_tr1 = if sparrow::sample::opt() { 0.06 } else { 0.1 };
                let mut sh = crate::compact::Sheet::new(inst, &q, l + over, true, sq_ltol, seed + round, 0.02);
                sh.shrink(l, 8.0, sq_tr1, &stop);
                let sec = t.elapsed().as_secs_f32();
                let jig_thresh = if sparrow::sample::opt() { 2.5 } else { 0.8 };
                let jig_max = if sparrow::sample::opt() { 10 } else { 8 };
                if sh.len() - l < jig_thresh { for _ in 0..jig_max { if stop() || sh.len() <= l { break; } sh.jig(l, 4.0, sq_tr1, &stop); } } // random pushes give a few tenths of a millimetre
                let (mut p, mut w) = (sh.layout(&q), sh.len());
                // Exact zero-corner-filling follow-up when within 3 mm: removes the 0.02 mm corner inflation.
                if sparrow::sample::opt() && w > l && w - l <= 3.0 && !stop() {
                    let rem_s = dl.saturating_duration_since(Instant::now()).as_secs_f32();
                    if rem_s >= 0.8 {
                        let ex_dl = (Instant::now() + Duration::from_secs_f32(rem_s.min(1.5))).min(dl);
                        let stop_ex = || hit.load(Relaxed) || Instant::now() >= ex_dl;
                        let mut sh2 = crate::compact::Sheet::new(inst, &p, w, true, 0.02, seed + round + 17, 0.0);
                        sh2.shrink(l, 2.0, 0.03, &stop_ex);
                        if sh2.len() < w {
                            p = sh2.layout(&p);
                            w = sh2.len();
                        }
                    }
                }
                let done = Instant::now() < dl && !hit.load(Relaxed);
                let mut g = lock.lock().unwrap();
                g.sheet.0 -= 1; if done { g.sqsec = g.sqsec.max(sec); }
                if done && w > l { g.sheet.3 = g.sheet.3.max(l + over - w); g.sheet.2 = (1.5 * g.sheet.3).max(8.0); } // not worth another try before the ends are about this close
                drop(g);
                let ok = w <= l && inst.export(&inst.shapes(&p)).0 >= n;
                if log { eprintln!("  {:.1}s SQUEEZE over {over:.1} -> {:.1} in {:.1}s {}", t0.elapsed().as_secs_f32(), w - l, t.elapsed().as_secs_f32(), if ok { "valid" } else if w <= l { "NOT VALID" } else { "" }); }
                if ok { hit.store(true, Relaxed); return Some(p); }
                // Near-miss rescue: uniformly scale x by l/w (spreading a few mm over all sets
                // instead of jamming the right wall), try fast LP resolve, then Sparrow LNS.
                if sparrow::sample::opt() && w > l && w - l <= 5.5 && !stop() {
                    let rem_s = dl.saturating_duration_since(Instant::now()).as_secs_f32();
                    if rem_s >= 1.2 {
                        let scale = (l / w).min(1.0);
                        let pressed: Vec<Pl> = p.iter().map(|&(idx, dt)| {
                            let (x, y) = dt.translation();
                            clamp(inst, (idx, DTransformation::new(dt.rotation(), (x * scale, y))), l)
                        }).collect();
                        let lp_dl = (Instant::now() + Duration::from_secs_f32((rem_s * 0.35).min(1.0))).min(dl);
                        if let Some(fixed) = crate::compact::resolve(inst, &pressed, &|| hit.load(Relaxed) || Instant::now() >= lp_dl) {
                            if inst.export(&inst.shapes(&fixed)).0 >= n {
                                hit.store(true, Relaxed);
                                return Some(fixed);
                            }
                        }
                        if !stop() {
                            let rem2 = dl.saturating_duration_since(Instant::now()).as_secs_f32();
                            if rem2 >= 0.9 {
                                let res_dl = (Instant::now() + Duration::from_secs_f32(rem2.min(2.4))).min(dl);
                                if let Ok(Some(fixed)) = attempt(inst, n, &pressed, &[], 1, seed + round * 31 + i as u64, res_dl, Disrupt::Lns) {
                                    if inst.export(&inst.shapes(&fixed)).0 >= n {
                                        hit.store(true, Relaxed);
                                        return Some(fixed);
                                    }
                                }
                            }
                        }
                    }
                }
                continue;
            }
            round += 1;
            let (x, e, kind, deepened) = {
                let mut g = lock.lock().unwrap();
                // least remaining length first, with a handicap for ends without recent gains and the usual first gains assumed for ends not searched yet
                let f = |c: &Couple, x: usize| { let r = |s: &Side| match s.runs { 0 => 1.0, 1 => 0.4, _ => 0.0 }; let s = &g.sides[x];
                    g.len(c) + dryc * s.dry as f32 + 0.1 * s.runs as f32 - bonus * (r(&g.sides[c.i]) + r(&g.sides[c.j])) + crowd * s.busy as f32 };
                let Some((_, x)) = g.pairs.iter().flat_map(|c| [(f(c, c.i), c.i), (f(c, c.j), c.j)]).filter(|(_, x)| g.sides[*x].busy == 0 || crowd > 0.0 && g.sides[*x].busy < 3 && g.sides[*x].runs > 1).min_by(|a, b| a.0.total_cmp(&b.0)) else { drop(g); std::thread::sleep(Duration::from_millis(5)); continue };
                // an end that does not get shorter any more: release more of the pattern
                let mut deepened = false;
                if g.sides[x].busy == 0 && g.sides[x].dry >= 2 && g.sides[x].wide < wmax {
                    if let Some(mut d) = deepen(inst, &g.sides[x], &g.blocks[g.sides[x].blk], wstep * inst.dmax) { d.wide += 1; d.dry = 1; g.sides[x] = d; deepened = true; }
                }
                let s = &mut g.sides[x];
                s.busy += 1; s.runs += 1;
                (x, s.e.clone(), if s.runs == 1 { 2 } else if s.runs == 2 || s.dry % 4 == 3 { 0 } else { 1 }, deepened)
            };
            let (sd, end) = (seed * 1000 + 100 * i as u64 + round, (Instant::now() + slice).min(dl));
            let l1 = e.l;
            let mut e = e;
            if sparrow::sample::opt() && deepened && kind != 2 {
                // Immediately harvest LP compression from the newly freed pattern pieces before hopping.
                compact_end(inst, &mut e, 5.0, &|| Instant::now() >= end);
            }
            let e = if kind == 2 { compact_end(inst, &mut e, 5.0, &|| Instant::now() >= end); e } else if kind == 1 { hop(inst, n, e, sd, end, &hit).ok()? } else { squeeze(inst, n, e, sd, 99, end, &hit).ok()? };
            let mut g = lock.lock().unwrap();
            let s = &mut g.sides[x];
            s.busy -= 1;
            let gain = s.e.l - e.l;
            if gain > 0.3 || kind == 2 { s.dry = 0; } else { s.dry += 1; }
            if gain > 0.0 { s.e = e; }
            let over = g.length() - l;
            if log { eprintln!("  {:.1}s end {x} run {} kind {kind}: -{:.1} (kept {:.1}) -> over {over:.1}", t0.elapsed().as_secs_f32(), g.sides[x].runs, l1 - g.sides[x].e.l, gain.max(0.0)); }
            let near = env("NEAR", if sparrow::sample::opt() { 10.0 } else { 6.0 });
            if over <= near && (over <= 0.0 || over < g.tested - 0.05) {
                g.tested = over;
                let c = g.pairs.iter().min_by(|a, b| g.len(a).total_cmp(&g.len(b))).unwrap();
                let q = if over <= 0.0 { g.layout(inst, c) } else { // nearly there: one more period of the pattern beside each end gives way
                    let (a, b, base) = (g.sides[c.i].clone(), g.sides[c.j].clone(), c.base); let bl = g.blocks[a.blk].clone();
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
                    let p = Pool { n, blocks: vec![bl], sides: vec![Side { blk: 0, ..a }, Side { blk: 0, ..b }], pairs: vec![], ..Default::default() };
                    let q = p.layout(inst, &Couple { i: 0, j: 1, base });
                    g = lock.lock().unwrap(); q
                };
                drop(g);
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

#[cfg(test)]
mod tests {
    use super::*;

    /// Swapping large pieces must not panic when every large piece (or all/all-but-one pieces) are frozen.
    #[test]
    fn swap_without_large() {
        let inst = Inst::load("../data/stress/concave.json").unwrap();
        let mut rng = Xoshiro256PlusPlus::seed_from_u64(1);
        let mut p: Vec<Pl> = vec![];
        let mut x = 10.0f32;
        for (i, pc) in inst.pieces.iter().enumerate() {
            let b = inst.items[i].shape_cd().bbox();
            let bw = b.x_max - b.x_min;
            for _ in 0..pc.qty {
                p.push((i, DTransformation::new(0.0, (x - b.x_min, 10.0 - b.y_min))));
                x += bw + 10.0;
            }
        }
        p.sort_by(|a, b| inst.items[b.0].area().total_cmp(&inst.items[a.0].area()));
        let l = x + 100.0;
        for free in [p.len().min(3), 1, 0] {
            let mut s = sep_for(&inst, 1, p.len() - free, l, &p, &mut rng).unwrap();
            for _ in 0..20 { disrupt_solution(&mut s, &DEFAULT_SPARROW_CONFIG.expl_cfg); }
            let q = to_pls(&s.prob.save());
            assert_eq!(q.len(), p.len());
            assert!(p[..p.len() - free].iter().all(|a| q.iter().any(|b| a.0 == b.0 && a.1.translation() == b.1.translation())));
        }
    }
}
