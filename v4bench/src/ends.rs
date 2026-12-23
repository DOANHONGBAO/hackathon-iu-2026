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
/// `rough`: return the least overlapping layout when they all fail
fn untangle(inst: &Inst, n: usize, c: &End, l: f32, pls: &[Pl], first: Kick, tries: usize, patience: usize, rough: bool, rng: &mut Xoshiro256PlusPlus, term: &Term) -> Result<Option<End>> {
    use sparrow::util::terminator::Terminator;
    let fr = pls[..c.f].to_vec();
    let mut sep = sep_for(inst, n, c.f, l, pls, rng)?;
    sep.config.iter_no_imprv_limit = patience;
    match first { Kick::None => {} Kick::Cluster => lns(inst, &mut sep), Kick::Swap => disrupt_solution(&mut sep, &DEFAULT_SPARROW_CONFIG.expl_cfg) }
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
fn hop(inst: &Inst, n: usize, start: End, seed: u64, dl: Instant, hit: &AtomicBool) -> Result<End> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let term = Term(dl, hit);
    let stop = || hit.load(Relaxed) || Instant::now() >= dl;
    let t: Vec<f32> = std::env::var("TUNEH").unwrap_or("10,1,1,30,5,15,8".into()).split(',').map(|x| x.parse().unwrap()).collect(); // widest, tries, temperature mm, patience, repair steps, longest layout and deepest overlap worth repairing
    let mut best = start.clone();
    let mut cur = start;
    let (mut nh, mut ok, mut up, t0) = (0, 0, 0, Instant::now());
    while !stop() {
        nh += 1;
        let d = rng.random_range(0.0..t[0]);
        let p = stretch(&cur, d, &mut rng);
        let kick = if rng.random_bool(0.6) { Kick::Cluster } else { Kick::Swap };
        let Some(mut e) = untangle(inst, n, &cur, cur.l + d, &p, kick, t[1] as usize, t[3] as usize, true, &mut rng, &term)? else { continue };
        if stop() { break; }
        // small overlaps that are left disappear when all pieces and the wall move together
        let Some((p, g)) = crate::endlp::repair(inst, &e.pls, e.l, e.f, e.left, 4.0, t[4] as usize, cur.l + t[5], t[6] as f64, &stop) else { continue };
        e.pls = if e.left { p.iter().map(|p| shift(p, g)).collect() } else { p }; e.l += g;
        ok += 1;
        compact_end(inst, &mut e, 3.0, &stop);
        if e.l < best.l - 0.01 { up += 1; best = e.clone(); }
        if e.l < cur.l - t[2] * rng.random::<f32>().ln() { cur = e; }
        if cur.l > best.l + 4.0 * t[2] { cur = best.clone(); }
    }
    if std::env::var("CMPLOG").is_ok() { eprintln!("HOPS {nh} separated {ok} better {up} in {:.1}s", t0.elapsed().as_secs_f32()); }
    Ok(best)
}

#[derive(Clone, Copy, PartialEq)]
enum Kick { None, Cluster, Swap }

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
