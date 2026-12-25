//! Periodic block: pack `k` sets on a cylinder (pattern repeats every `w` mm along the fabric length).
use crate::inst::{Inst, Pl};
use anyhow::Result;
use jagua_rs::Instant;
use jagua_rs::geometry::DTransformation;
use jagua_rs::probs::spp::entities::{SPPlacement, SPProblem, SPSolution};
use rand::rngs::Xoshiro256PlusPlus;
use rand::{RngExt, SeedableRng};
use sparrow::config::DEFAULT_SPARROW_CONFIG;
use sparrow::consts::LBF_SAMPLE_CONFIG;
use sparrow::optimizer::explore::disrupt_solution;
use sparrow::optimizer::lbf::LBFBuilder;
use sparrow::optimizer::separator::Separator;
use sparrow::quantify::tracker::Period;
use sparrow::util::listener::DummySolListener;
use sparrow::util::terminator::BasicTerminator;

#[derive(Clone, Debug)]
pub struct Block { pub k: usize, pub w: f32, /** x in [0,w) */ pub pls: Vec<Pl> }

impl Block {
    pub fn density(&self, i: &Inst) -> f64 { self.k as f64 * i.set_area / (self.w as f64 * i.w) }
    /// The same pattern with every piece twice, in a period twice as long: more room for improvements. A symmetric block stays symmetric
    pub fn double(&self) -> Block {
        let far = self.pls.iter().map(|p| { let (x, y) = p.1.translation(); (p.0, DTransformation::new(p.1.rotation(), (x + self.w, y))) });
        Block { k: 2 * self.k, w: 2.0 * self.w, pls: self.pls.iter().copied().chain(far).collect() }
    }
}

pub fn until(t: Instant) -> BasicTerminator { BasicTerminator { timeout: Some(t) } }

// dev: best block at the times (s) given in CKPT, to learn how early the final quality shows
thread_local! { pub static CK: std::cell::RefCell<Vec<Block>> = const { std::cell::RefCell::new(vec![]) }; }

pub fn solve_block(inst: &Inst, k: usize, seed: u64, deadline: Instant, target_w: f32, init: Option<&Block>, expl: f32) -> Result<Block> { solve_block_sym(inst, k, seed, deadline, target_w, init, expl, false) }

/// A block search that can be paused and resumed
pub struct Run<'a> {
    inst: &'a Inst, pub k: usize, pub id: usize, rng: Xoshiro256PlusPlus, sep: Separator, best: (SPSolution, Period), feas: bool,
    pool: Vec<(SPSolution, f32)>, step: f32, sym_h: f32, lns_p: f64, target_w: f32, done: bool,
}

impl<'a> Run<'a> {
    pub fn new(inst: &'a Inst, k: usize, seed: u64, target_w: f32, init: Option<&Block>, sym: bool) -> Result<Self> {
        let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
        let cfg = DEFAULT_SPARROW_CONFIG;
        let d = inst.dmax + 2.0;
        let min_w = inst.min_w;
        let sym_h = if sym && init.is_none() { (inst.w - 2.0 * crate::inst::PAD) as f32 } else { 0.0 };
        let (w0, pls) = match init {
            None if sym_h > 0.0 && k % 2 == 1 => { // pieces that occur twice form symmetric pairs, the odd one of each type is free
                let mut half: Vec<usize> = vec![]; let mut odd: Vec<usize> = vec![];
                for (i, p) in inst.pieces.iter().enumerate() { let q = p.qty * k; half.extend(std::iter::repeat_n(i, q / 2)); if q % 2 == 1 { odd.push(i); } }
                // random start: an overlapping layout at a relaxed period that the separator untangles
                let w = ((inst.set_area * k as f64 / inst.w) as f32 * 1.35).max(min_w);
                let mut put = |i: usize| (i, sparrow::sample::uniform_sampler::convert_sample_to_closest_feasible(DTransformation::new(rng.random_range(0.0..6.28), (rng.random_range(0.0..w), rng.random_range(0.0..sym_h))), &inst.items[i]));
                let a: Vec<Pl> = half.into_iter().map(&mut put).map(|p| crate::global::clamp_y(inst, p)).collect();
                let img: Vec<Pl> = a.iter().map(|(i, dt)| { let (x, y) = dt.translation(); (*i, DTransformation::new(sparrow::quantify::tracker::half_turn(dt.rotation()), (-x, sym_h - y))) }).collect();
                let o: Vec<Pl> = odd.into_iter().map(&mut put).map(|p| crate::global::clamp_y(inst, p)).collect();
                (w, [a, img, o].concat())
            }
            None if sym_h > 0.0 => { // half of the sets from LBF, the other half is their image
                let lbf = LBFBuilder::new(inst.sp(k / 2, (inst.set_area * (k / 2) as f64 / inst.w) as f32), Xoshiro256PlusPlus::seed_from_u64(rng.random()), LBF_SAMPLE_CONFIG)?.construct()?.prob;
                let half: Vec<Pl> = lbf.layout().placed_items().values().map(|pi| (pi.item().idx(), pi.d_transf())).collect();
                let img = half.iter().map(|(i, dt)| { let (x, y) = dt.translation(); (*i, DTransformation::new(sparrow::quantify::tracker::half_turn(dt.rotation()), (-x, sym_h - y))) }).collect::<Vec<_>>();
                ((2.0 * lbf.strip_width()).max(min_w), [half, img].concat())
            }
            Some(b) => (b.w, b.pls.clone()),
            None => {
                let lbf = LBFBuilder::new(inst.sp(k, (inst.set_area * k as f64 / inst.w) as f32), Xoshiro256PlusPlus::seed_from_u64(rng.random()), LBF_SAMPLE_CONFIG)?.construct()?.prob;
                (lbf.strip_width().max(min_w), lbf.layout().placed_items().values().map(|pi| (pi.item().idx(), pi.d_transf())).collect())
            }
        };
        let per = Period::new(w0, d).with_sym(sym_h);
        let mut prob = SPProblem::new(inst.sp(k, per.container_width()))?;
        for (item_idx, dt) in pls {
            let (x, y) = dt.translation();
            prob.place_item(SPPlacement { item_idx, d_transf: per.wrap(DTransformation::new(dt.rotation(), (x + per.m, y))) });
        }
        let mut sc = cfg.expl_cfg.separator_config;
        // tuned on six development files: far less patience than Sparrow's default (200 iterations, 3 strikes)
        sc.sample_config.n_container_samples = 25; sc.iter_no_imprv_limit = 40; sc.strike_limit = 1;
        if let Ok(v) = std::env::var("TUNE") { // dev only: container,focussed,descents,no_improve,strikes
            let v: Vec<usize> = v.split(',').map(|x| x.parse().unwrap()).collect();
            sc.sample_config.n_container_samples = v[0]; sc.sample_config.n_focussed_samples = v[1]; sc.sample_config.n_coord_descents = v[2]; sc.iter_no_imprv_limit = v[3]; sc.strike_limit = v[4];
        }
        sc.n_workers = 1; sc.log_level = log::Level::Debug;
        let mut sep = Separator::new_periodic(prob, Xoshiro256PlusPlus::seed_from_u64(rng.random()), sc, Some(per));
    let best = (sep.prob.save(), per);
        let lns_p: f64 = std::env::var("LNSP").ok().and_then(|v| v.parse().ok()).unwrap_or(0.5);
        Ok(Run { inst, k, id: 0, rng, sep, best, feas: false, pool: vec![], step: if init.is_some() { 0.002f32 } else { 0.01 }, sym_h, lns_p, target_w, done: false })
    }

    /// Best block so far (None while the starting layout still overlaps)
    pub fn block(&self) -> Option<Block> {
        let b = &self.best;
        self.feas.then(|| Block { k: self.k, w: b.1.w, pls: b.0.layout_snapshot().placed_items().values().map(|pi| { let (x, y) = pi.d_transf().translation(); (pi.item().idx(), DTransformation::new(pi.d_transf().rotation(), (x - b.1.m, y))) }).collect() })
    }

    pub fn explore(&mut self, start: Instant, expl_end: Instant) -> Result<()> {
        let term = until(expl_end);
        let mut lst = DummySolListener {};
        let ck: Vec<f32> = std::env::var("CKPT").map(|v| v.split(',').map(|x| x.parse().unwrap()).collect()).unwrap_or_default();
        while Instant::now() < expl_end && !self.done {
            CK.with_borrow_mut(|c| while c.len() < ck.len() && start.elapsed().as_secs_f32() >= ck[c.len()] { c.push(self.block().unwrap_or(Block { k: self.k, w: 1e6, pls: vec![] })); });
            let (sol, ct) = self.sep.separate(&term, &mut lst);
            let loss = ct.get_total_loss();
            if loss == 0.0 {
                let p = self.sep.ct.period.unwrap();
                self.best = (sol, p); self.feas = true;
                if p.w <= self.target_w { self.done = true; break; }
                if !self.pool.is_empty() { self.step = (self.step * 0.5).max(0.001); }
                self.pool.clear();
                let nw = (p.w * (1.0 - self.step)).max(self.inst.min_w);
                if nw >= p.w { self.done = true; break; }
                let split = self.rng.random_range(0.0..p.w);
                self.sep.change_period(nw, split)?;
            } else {
                let at = self.pool.partition_point(|(_, o)| *o < loss);
                self.pool.insert(at, (sol, loss));
                let r: f32 = self.rng.random::<f32>() * self.rng.random::<f32>();
                let pick = self.pool[(r * self.pool.len() as f32) as usize].0.clone();
                self.sep.rollback(&pick, None);
                if self.sym_h > 0.0 { crate::global::lns_sym(self.inst, &mut self.sep) } else if self.lns_p > 0.0 && self.rng.random_bool(self.lns_p) { crate::global::lns(self.inst, &mut self.sep) } else { disrupt_solution(&mut self.sep, &DEFAULT_SPARROW_CONFIG.expl_cfg) }
            }
        }
        Ok(())
    }
}

/// `sym`: search 180-degree symmetric blocks (k even, fresh start only); the symmetry is dropped for the final compression
pub fn solve_block_sym(inst: &Inst, k: usize, seed: u64, deadline: Instant, target_w: f32, init: Option<&Block>, expl: f32, sym: bool) -> Result<Block> {
    let start = Instant::now();
    let mut run = Run::new(inst, k, seed, target_w, init, sym)?;
    let total = (deadline - start).as_secs_f32();
    run.explore(start, start + std::time::Duration::from_secs_f32(total * expl))?;
    let Run { mut sep, mut best, mut rng, sym_h, .. } = run;
    let min_w = inst.min_w;
    let mut lst = DummySolListener {};
    if sym_h > 0.0 && std::env::var("SYMCHK").is_ok() { // dev check: largest distance between a piece and the image of its partner
        let v: Vec<_> = best.0.layout_snapshot().placed_items().values().map(|p| (p.item().idx(), p.d_transf())).collect();
        let d: Vec<f32> = v.iter().enumerate().map(|(x, (i, dt))| v.iter().enumerate().filter(|(y, (j, _))| x != *y && i == j).map(|(_, (_, o))| best.1.pose_dist(best.1.image(*dt), *o)).fold(f32::MAX, f32::min)).collect();
        let e = d.iter().filter(|x| **x < 0.5).fold(0.0f32, |a, b| a.max(*b));
        eprintln!("SYMCHK k{k} pieces {} paired {} max error {e:.4} mm", d.len(), d.iter().filter(|x| **x < 0.5).count());
    }
    best.1 = best.1.with_sym(0.0);
    // compression
    let term = until(deadline);
    while Instant::now() < deadline && best.1.w > target_w {
        let f = (start.elapsed().as_secs_f32() / total - expl).max(0.0) / (1.0 - expl);
        let st = 0.001 + f * (0.00005 - 0.001);
        sep.prob.restore(&best.0); sep.reset(Some(best.1));
        let nw = (best.1.w * (1.0 - st)).max(min_w);
        if nw >= best.1.w { break; }
        let split = rng.random_range(0.0..best.1.w);
        sep.change_period(nw, split)?;
        let (sol, ct) = sep.separate(&term, &mut lst);
        if ct.get_total_loss() == 0.0 { best = (sol, sep.ct.period.unwrap()); }
    }
    let p = best.1;
    let pls = best.0.layout_snapshot().placed_items().values().map(|pi| {
        let (x, y) = pi.d_transf().translation();
        (pi.item().idx(), DTransformation::new(pi.d_transf().rotation(), (x - p.m, y)))
    }).collect();
    Ok(Block { k, w: p.w, pls })
}


/// Loosen - remove/replace - tighten: widen the block a little, re-place a cluster of pieces, shrink back below the best period; repeat
pub fn refine_loose(inst: &Inst, init: &Block, seed: u64, deadline: Instant) -> Result<Block> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let cfg = DEFAULT_SPARROW_CONFIG;
    let per = Period::new(init.w, inst.dmax + 2.0);
    let mut prob = SPProblem::new(inst.sp(init.k, per.container_width()))?;
    for &(item_idx, dt) in &init.pls {
        let (x, y) = dt.translation();
        prob.place_item(SPPlacement { item_idx, d_transf: per.wrap(DTransformation::new(dt.rotation(), (x + per.m, y))) });
    }
    let mut sc = cfg.expl_cfg.separator_config;
    sc.sample_config.n_container_samples = 25; sc.iter_no_imprv_limit = 40; sc.strike_limit = 1;
    sc.n_workers = 1; sc.log_level = log::Level::Debug;
    let mut sep = Separator::new_periodic(prob, Xoshiro256PlusPlus::seed_from_u64(rng.random()), sc, Some(per));
    let term = until(deadline);
    let mut lst = DummySolListener {};
    let mut best: (SPSolution, Period) = (sep.prob.save(), per);
    while Instant::now() < deadline {
        sep.prob.restore(&best.0); sep.reset(Some(best.1));
        let split = rng.random_range(0.0..best.1.w);
        sep.change_period(best.1.w * (1.0 + rng.random_range(0.002..0.02)), split)?;
        crate::global::lns(inst, &mut sep);
        let mut fails = 0;
        let mut cur: Option<(SPSolution, Period)> = None;
        while Instant::now() < deadline {
            let (sol, ct) = sep.separate(&term, &mut lst);
            if ct.get_total_loss() == 0.0 {
                let p = sep.ct.period.unwrap();
                if p.w < best.1.w { best = (sol.clone(), p); }
                cur = Some((sol, p)); fails = 0;
            } else {
                fails += 1;
                if fails > 2 { break; }
                if let Some((s, p)) = &cur { sep.prob.restore(s); sep.reset(Some(*p)); } else { sep.rollback(&sol, None); crate::global::lns(inst, &mut sep); continue; }
            }
            // half of the way back at a time, then small steps below the best
            let p = sep.ct.period.unwrap();
            let above = p.w - best.1.w * 0.9998;
            let step = if above > 0.0 { (above * 0.5).max(best.1.w * 0.0005) } else { best.1.w * 0.0005 };
            let nw = (p.w - step / (1 << fails) as f32).max(inst.min_w);
            if nw >= p.w { break; }
            let split = rng.random_range(0.0..p.w);
            sep.change_period(nw, split)?;
        }
    }
    let p = best.1;
    let pls = best.0.layout_snapshot().placed_items().values().map(|pi| { let (x, y) = pi.d_transf().translation(); (pi.item().idx(), DTransformation::new(pi.d_transf().rotation(), (x - p.m, y))) }).collect();
    Ok(Block { k: init.k, w: p.w, pls })
}

/// Basin hopping: widen the block a little, re-place a cluster of pieces, separate, compact everything together; keep the result if shorter
pub fn refine_hop(inst: &Inst, init: &Block, seed: u64, deadline: Instant) -> Result<Block> { hop_with(inst, init, seed, deadline, Hop::default()) }

/// lo..hi: random extra length before the separation; retry: extra length after a failed separation; swap: share of moves that exchange large pieces;
/// flip: share of moves that turn one or two pieces by 180 degrees in place
#[derive(Clone, Copy, Debug)]
pub struct Hop { pub lo: f32, pub hi: f32, pub retry: f32, pub swap: f64, pub flip: f64, pub temp: f32, /* leftover overlaps up to this depth (mm) go to the linear programme */ pub deep: f64, pub tr1: f64, /* separation gives up after this many iterations without progress */ pub pat: usize, /* keep symmetric blocks symmetric */ pub sym: bool, /* share of the pieces re-placed by one move */ pub size: (f32, f32), /* share of the re-placements around an empty spot */ pub hole: f64, /* symmetric exchange */ pub xch: f64, /* small piece into an empty spot */ pub fill: f64, /* share of moves that push the pieces around an empty spot away and put a piece there */ pub dig: f64, pub lazy: f64, pub ltol: f64, pub tr0: f64, pub rf: f64, /* share of the moves that start at a piece that keeps the period from shrinking (fixed angles only) */ pub aim: f64 }
impl Default for Hop { fn default() -> Self { Hop { lo: 0.0, hi: 0.02, retry: 0.02, swap: 0.15, flip: 0.3, temp: 0.002, deep: 0.0, tr1: 0.1, pat: 15, sym: true, size: (0.04, 0.15), hole: 0.5, xch: 0.4, fill: 0.0, dig: 0.0, lazy: 0.0, ltol: 1e-2, tr0: 8.0, rf: 1.5, aim: 0.0 } } }
impl Hop {
    /// The same moves in mm and in pieces for a block `m` times as long
    fn longer(self, m: f32) -> Hop { Hop { lo: self.lo / m, hi: self.hi / m, retry: self.retry / m, temp: self.temp / m, size: (self.size.0 / m, self.size.1 / m), ..self } }
}

/// dev: totals of `hop_with` over all threads: moves, separated, better; microseconds spent on separation and compaction
pub static HOPS: [std::sync::atomic::AtomicU64; 5] = [const { std::sync::atomic::AtomicU64::new(0) }; 5];

pub fn hop_with(inst: &Inst, init: &Block, seed: u64, deadline: Instant, h: Hop) -> Result<Block> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let cfg = DEFAULT_SPARROW_CONFIG;
    let mut sc = cfg.expl_cfg.separator_config;
    sc.sample_config.n_container_samples = 25; sc.iter_no_imprv_limit = h.pat; sc.strike_limit = 1;
    sc.n_workers = 1; sc.log_level = log::Level::Debug;
    let term = until(deadline);
    let mut lst = DummySolListener {};
    let mut best = init.clone();
    let mut cur = init.clone(); // may be slightly worse than the best
    let (mut t_ok, mut t_fail, mut t_cmp) = (0f32, 0f32, 0f32);
    let (mut tries, mut ok, mut up) = ([0; 4], [0; 4], [0; 4]); // per kind of move: reinsertion, exchange, flip, filling
    let sym = h.sym && crate::compact::is_sym(inst, init);
    let sym_h = if sym { (inst.w - 2.0 * crate::inst::PAD) as f32 } else { 0.0 };
    let push = |b: &Block| if h.aim > 0.0 { crate::compact::forces(inst, b, sym).filter(|f| f.iter().sum::<f64>() > 0.1) } else { None };
    let mut load = push(&cur);
    while Instant::now() < deadline {
        let u: f64 = rng.random();
        let mv = if u < h.flip { 2 } else if u < h.flip + if sym { h.xch } else { h.swap } { 1 } else if sym && u < h.flip + h.xch + h.fill + h.dig { 3 } else { 0 };
        tries[mv] += 1;
        let t1 = Instant::now();
        let per = Period::new(cur.w, inst.dmax + 2.0).with_sym(sym_h);
        let mut prob = SPProblem::new(inst.sp(cur.k, per.container_width()))?;
        for &(item_idx, dt) in &cur.pls {
            let (x, y) = dt.translation();
            prob.place_item(SPPlacement { item_idx, d_transf: per.wrap(DTransformation::new(dt.rotation(), (x + per.m, y))) });
        }
        let mut sep = Separator::new_periodic(prob, Xoshiro256PlusPlus::seed_from_u64(rng.random()), sc, Some(per));
        let split = rng.random_range(0.0..cur.w);
        sep.change_period(cur.w * (1.0 + rng.random_range(h.lo..h.hi)), split)?;
        let aim = load.as_deref().filter(|_| rng.random_bool(h.aim)).and_then(|w| { // the pieces are still in the order of `cur.pls`
            let mut u = rng.random::<f64>() * w.iter().sum::<f64>();
            let i = w.iter().position(|w| { u -= w; u < 0.0 })?;
            sep.prob.layout().placed_items().iter().nth(i).filter(|p| p.1.item().idx() == cur.pls[i].0).map(|p| (i, p.0))
        });
        let at = aim.map(|a| a.1);
        match mv {
            0 => if sym { crate::global::lns_sym_with(inst, &mut sep, h.size.0, h.size.1, h.hole, at) } else { crate::global::lns_at(inst, &mut sep, at) },
            1 => if sym { crate::global::exchange_sym(inst, &mut sep, at) } else { disrupt_solution(&mut sep, &cfg.expl_cfg) },
            3 => if h.dig > 0.0 { crate::global::dig_sym(inst, &mut sep) } else { crate::global::fill_sym(inst, &mut sep) },
            _ => for j in 0..rng.random_range(1..=2) {
                let i = rng.random_range(0..sep.prob.layout().placed_items().len());
                let i = aim.filter(|_| j == 0).map_or(i, |a| a.0);
                let (pk, idx, dt) = sep.prob.layout().placed_items().iter().nth(i).map(|(k, p)| (k, p.item().idx(), p.d_transf())).unwrap();
                let c = inst.items[idx].shape_cd().centroid(); // turn about the piece's own centre
                let (a, (x, y)) = (dt.rotation(), dt.translation());
                let (gx, gy) = (c.0 * a.cos() - c.1 * a.sin(), c.0 * a.sin() + c.1 * a.cos());
                let to = DTransformation::new(sparrow::quantify::tracker::half_turn(a), (x + 2.0 * gx, y + 2.0 * gy));
                if sym { sep.move_pair(pk, to); } else { sep.move_item(pk, to); }
            },
        }
        let (mut sol, mut ct) = sep.separate(&term, &mut lst);
        if ct.get_total_loss() > 0.0 && h.retry > 0.0 && h.deep == 0.0 { // nearly there: give it a little more room, the compaction takes it back
            let split = rng.random_range(0.0..cur.w);
            let w = sep.ct.period.unwrap().w * (1.0 + h.retry);
            sep.rollback(&sol, Some(&ct)); sep.change_period(w, split)?;
            (sol, ct) = sep.separate(&term, &mut lst);
        }
        let clean = ct.get_total_loss() == 0.0;
        if !clean && h.deep == 0.0 { t_fail += t1.elapsed().as_secs_f32(); continue; }
        t_ok += t1.elapsed().as_secs_f32();
        if clean { ok[mv] += 1; }
        let p = sep.ct.period.unwrap();
        let pls = sol.layout_snapshot().placed_items().values().map(|pi| { let (x, y) = pi.d_transf().translation(); (pi.item().idx(), DTransformation::new(pi.d_transf().rotation(), (x - p.m, y))) }).collect();
        let t2 = Instant::now();
        let raw = Block { k: cur.k, w: p.w, pls };
        let o = crate::compact::Opt { goal: (cur.w * (1.0 + h.temp)) as f64, tr1: h.tr1, sym, lazy: h.lazy, ltol: h.ltol, tr0: h.tr0, rf: h.rf, ..Default::default() };
        let b = if clean { crate::compact::compact_with(inst, &raw, deadline, o) } else {
            let b = crate::compact::compact_with(inst, &raw, deadline, crate::compact::Opt { deep: h.deep, ..o });
            if b.pls == raw.pls && b.w == raw.w { t_cmp += t2.elapsed().as_secs_f32(); continue; } // overlaps stayed
            ok[mv] += 1; b
        };
        t_cmp += t2.elapsed().as_secs_f32();
        if b.w < best.w - 1e-3 { up[mv] += 1; best = b.clone(); }
        if b.w < cur.w * (1.0 + h.temp * rng.random::<f32>()) { cur = b; } else if rng.random_bool(0.05) { cur = best.clone(); } else { continue; }
        load = push(&cur);
    }
    for (h, v) in HOPS.iter().zip([tries.iter().sum::<u64>(), ok.iter().sum(), up.iter().sum(), ((t_ok + t_fail) * 1e6) as u64, (t_cmp * 1e6) as u64]) { h.fetch_add(v, std::sync::atomic::Ordering::Relaxed); }
    if std::env::var("CMPLOG").is_ok() { eprintln!("HOP k{} {:.2} -> {:.2} tries {tries:?} separated {ok:?} better {up:?} secs separated {t_ok:.1} failed {t_fail:.1} compaction {t_cmp:.1}", init.k, init.density(inst) * 100.0, best.density(inst) * 100.0); }
    Ok(best)
}

/// A symmetric block from a layout with small overlaps (`grid::start`): separate, with a little more room after every failure, then compact.
/// Also returns by how much the period had to grow before the compaction. None: the overlaps stayed
fn settle(inst: &Inst, k: usize, w: f32, pls: &[Pl], seed: u64, deadline: Instant) -> Result<Option<(Block, f32)>> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let per = Period::new(w, inst.dmax + 2.0).with_sym((inst.w - 2.0 * crate::inst::PAD) as f32);
    let mut prob = SPProblem::new(inst.sp(k, per.container_width()))?;
    for p in pls {
        let (item_idx, dt) = crate::global::clamp_y(inst, *p); let (x, y) = dt.translation();
        prob.place_item(SPPlacement { item_idx, d_transf: per.wrap(DTransformation::new(dt.rotation(), (x + per.m, y))) });
    }
    let mut sc = DEFAULT_SPARROW_CONFIG.expl_cfg.separator_config;
    sc.sample_config.n_container_samples = 25; sc.iter_no_imprv_limit = 40; sc.strike_limit = 1; sc.n_workers = 1; sc.log_level = log::Level::Debug;
    let mut sep = Separator::new_periodic(prob, Xoshiro256PlusPlus::seed_from_u64(rng.random()), sc, Some(per));
    for _ in 0..12 {
        let (sol, ct) = sep.separate(&until(deadline), &mut DummySolListener {});
        let p = sep.ct.period.unwrap();
        if ct.get_total_loss() == 0.0 {
            let pls = sol.layout_snapshot().placed_items().values().map(|pi| { let (x, y) = pi.d_transf().translation(); (pi.item().idx(), DTransformation::new(pi.d_transf().rotation(), (x - p.m, y))) }).collect();
            return Ok(Some((crate::compact::compact_with(inst, &Block { k, w: p.w, pls }, deadline, crate::compact::Opt { sym: true, ..Default::default() }), p.w / w)));
        }
        if Instant::now() >= deadline { break; }
        sep.rollback(&sol, Some(&ct));
        let split = rng.random_range(0.0..p.w);
        sep.change_period(p.w * 1.008, split)?;
    }
    Ok(None)
}

/// Starts from the grid search: share of all starts, their first density, share of overlap at which they get shorter, time relative to a probe, annealing
#[derive(Clone, Copy)]
struct Cells { share: f64, dens: f64, tol: f64, secs: f32, temp: (f64, f64) }
/// dev: how a start went: from the grid, sets, density on the grid, moves, cells covered twice, growth of the period while separating, density of the block, seconds
pub type Born = (bool, usize, f64, usize, i64, f32, f64, f32);

/// Asynchronous successive halving over an unlimited stream of independent starts. A start is judged by its COMPACTED block after a short
/// probe (raw density in the first seconds says nothing about the end result); the best third at every level is resumed for twice as long.
/// After `hop_at` no new starts are made: the leading blocks are improved by hopping (`hop_with`) in short slices, and the number of blocks that
/// still get slices shrinks until `end`. Work can be paused at any deadline and resumed later.
pub struct Arena<'a> {
    inst: &'a Inst, search: &'a Inst, ks: Vec<(usize, bool)>, seed: u64, probe: f32, hop_at: Instant, end: Instant, th: usize, free: f32, /** aimed share of the moves */ aim: f64, twice: Twice, cells: Cells, maps: Option<crate::grid::Maps>,
    st: std::sync::Mutex<ArenaState<'a>>,
}
/// Doubling of the best blocks: from this part of the hopping time on, how many blocks, share of the hops that the doubled blocks get, most pieces
#[derive(Clone, Copy)]
struct Twice { from: f32, top: usize, share: f64, max: usize }
struct Entry<'a> { run: Option<Run<'a>>, dens: f64 }
#[derive(Default)]
struct ArenaState<'a> { rungs: Vec<Vec<Entry<'a>>>, paused: Vec<(Run<'a>, usize, f32)>, blocks: Vec<Line>, starts: usize, refined: usize, gained: usize, /** hops on doubled blocks and their gains */ twice: (usize, usize), /** time and density at every gain of the densest block */ trace: Vec<(Instant, f64)>, born: Vec<Born> }
/// A block with the hopping time spent on it and the number of threads working on it now; `id` stays the same while the block is improved.
/// `of`: this block began as two copies of that one
#[derive(Clone)]
struct Line { b: Block, secs: f32, busy: usize, id: usize, of: Option<usize> }
enum Job<'a> { Explore(Run<'a>, usize, f32), Start(usize), Grid(usize), Hop(Block, usize, u64, f32) }
const COPY: usize = 1 << 40; // added to the id of a block for its doubled version

impl<'a> Arena<'a> {
    pub fn new(inst: &'a Inst, coarse: Option<&'a Inst>, ks: Vec<(usize, bool)>, seed: u64, probe: f32, hop_at: Instant, end: Instant, th: usize) -> Self {
        let env = |k: &str, d: f64| std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d);
        let twice = Twice { from: env("DBL", 9.0) as f32, top: env("DBLTOP", 2.0) as usize, share: env("DBLSHARE", 0.5), max: env("DBLMAX", 1e9) as usize };
        let two = |k: &str, a: f64, b: f64| std::env::var(k).ok().and_then(|v| { let (a, b) = v.split_once(',')?; Some((a.parse().ok()?, b.parse().ok()?)) }).unwrap_or((a, b));
        let cells = Cells { share: env("GRID", 0.0), dens: env("GRIDD", 0.76), tol: env("GRIDO", 0.003), secs: env("GRIDS", 1.0) as f32, temp: two("GRIDT", 60.0, 3.0) };
        let maps = if cells.share > 0.0 { crate::grid::Maps::new(inst, env("GRIDG", 4.0) as f32, env("GRIDR", 10.0) as f32, env("GRIDB", 8.0) as i32) } else { None };
        Arena { inst, search: coarse.unwrap_or(inst), ks, seed, probe, hop_at, end, th, free: env("FREEAT", 2.0) as f32, aim: env("AIM", 0.0), twice, cells, maps, st: Default::default() }
    }

    /// Goes on from finished blocks; call before the first `advance`
    pub fn load(&self, blocks: &[Block]) {
        let mut s = self.st.lock().unwrap();
        for (i, b) in blocks.iter().enumerate() { self.add(&mut s, b.clone(), i); }
    }
    /// Seconds after `t0` and density at every gain of the densest block; hops, hops on doubled blocks and their gains
    pub fn trace(&self, t0: Instant) -> (Vec<(f32, f64)>, usize, (usize, usize)) { let s = self.st.lock().unwrap(); (s.trace.iter().map(|t| (t.0.saturating_duration_since(t0).as_secs_f32(), t.1)).collect(), s.refined, s.twice) }

    pub fn born(&self) -> Vec<Born> { self.st.lock().unwrap().born.clone() }

    /// Doubled versions of the best blocks; one that is behind its original starts again from two copies
    fn double(&self, s: &mut ArenaState<'a>) -> bool {
        let per = self.inst.pieces.iter().map(|p| p.qty).sum::<usize>();
        let top: Vec<(Block, usize)> = s.blocks.iter().filter(|l| l.of.is_none() && 2 * l.b.k * per <= self.twice.max).take(self.twice.top).map(|l| (l.b.clone(), l.id)).collect();
        for (b, id) in &top {
            match s.blocks.iter_mut().find(|l| l.of == Some(*id)) {
                Some(l) => if l.b.density(self.inst) < b.density(self.inst) - 1e-6 { l.b = b.double(); },
                None => s.blocks.push(Line { b: b.double(), secs: 0.0, busy: 0, id: id + COPY, of: Some(*id) }),
            }
        }
        self.sort(s);
        !top.is_empty()
    }

    fn pick(&self) -> Job<'a> {
        let mut g = self.st.lock().unwrap();
        let s = &mut *g;
        let now = Instant::now();
        if now >= self.hop_at && !s.blocks.is_empty() {
            s.rungs.clear(); s.paused.clear();
            let p = (now - self.hop_at).as_secs_f32() / (self.end - self.hop_at).as_secs_f32().max(1e-3);
            let m = ((3 * self.th) as f32 * (1.0 - 1.3 * p)).max(2.0) as usize; // blocks are kept sorted
            s.refined += 1;
            // every 1 / share-th hop goes to a doubled block
            let twice = p >= self.twice.from && (s.refined as f64 * self.twice.share).fract() + self.twice.share >= 1.0 && self.double(s);
            let (l, m) = if twice { s.twice.0 += 1; (s.blocks.iter_mut().filter(|l| l.of.is_some()).take(self.twice.top).min_by(|a, b| (a.secs + 1e3 * a.busy as f32).total_cmp(&(b.secs + 1e3 * b.busy as f32))).unwrap(), 2.0) }
                else { (s.blocks.iter_mut().filter(|l| l.of.is_none()).take(m).min_by(|a, b| (a.secs + 1e3 * a.busy as f32).total_cmp(&(b.secs + 1e3 * b.busy as f32))).unwrap(), 1.0) };
            l.busy += 1;
            return Job::Hop(l.b.clone(), l.id, self.seed * 7000 + s.refined as u64, m);
        }
        if let Some((r, l, t)) = s.paused.pop() { return Job::Explore(r, l, t); }
        // promote: highest level first, only from the best third of that level
        for l in (0..s.rungs.len().min(3)).rev() {
            let mut o: Vec<usize> = (0..s.rungs[l].len()).collect();
            o.sort_by(|a, b| s.rungs[l][*b].dens.total_cmp(&s.rungs[l][*a].dens));
            for &i in o.iter().take(o.len() / 3) {
                if let Some(r) = s.rungs[l][i].run.take() { return Job::Explore(r, l + 1, self.probe * (2u32 << l) as f32); }
            }
            for &i in o.iter().skip(o.len() / 2 + 8) { s.rungs[l][i].run = None; } // will not come back: free the memory
        }
        s.starts += 1;
        let i = s.starts - 1; let (k, sym) = self.ks[i % self.ks.len()];
        if self.maps.is_some() && sym && k % 2 == 0 && ((i + 1) as f64 * self.cells.share).fract() + self.cells.share >= 1.0 { Job::Grid(i) } else { Job::Start(i) }
    }

    pub fn advance(&self, th: usize, deadline: Instant) {
        let secs = |t: f32| std::time::Duration::from_secs_f32(t.max(0.0));
        let left = || deadline.saturating_duration_since(Instant::now()).as_secs_f32();
        crate::par(th, |_| while left() > 1.0 {
            let (mut r, l, t) = match self.pick() {
                Job::Hop(b, id, sd, m) => {
                    let t = self.slice(b.k).min(left() - 0.7);
                    // symmetric blocks have half the variables; near the end the symmetry is given up for the last bit
                    let p = 1.0 - self.end.saturating_duration_since(Instant::now()).as_secs_f32() / (self.end - self.hop_at).as_secs_f32().max(1e-3);
                    let c = sparrow::prof::now();
                    let n = hop_with(self.inst, &b, sd, Instant::now() + secs(t), Hop { sym: p < self.free, aim: self.aim, ..Hop::default().longer(m) });
                    sparrow::prof::add(13, c);
                    let mut s = self.st.lock().unwrap();
                    if let Some(l) = s.blocks.iter_mut().find(|l| l.id == id) {
                        l.busy -= 1; l.secs += t;
                        if let Ok(n) = n && n.density(self.inst) > l.b.density(self.inst) + 1e-6 { l.b = n; s.gained += 1; if m > 1.0 { s.twice.1 += 1; } }
                    }
                    self.sort(&mut s);
                    let d = s.blocks[0].b.density(self.inst);
                    if s.trace.last().is_none_or(|t| d > t.1 + 1e-6) { s.trace.push((Instant::now(), d)); }
                    continue;
                }
                Job::Grid(i) => {
                    let (k, t0) = (self.ks[i % self.ks.len()].0, Instant::now());
                    let sd = self.seed * 1000 + i as u64;
                    let end = t0 + secs((self.probe * r_scale(self.inst, k) * self.cells.secs).min(left() - 0.7));
                    let (w, pls, moves, over) = crate::grid::start(self.inst, self.maps.as_ref().unwrap(), k, self.cells.dens, self.cells.tol, sd, end, self.cells.temp);
                    let dens = Block { k, w, pls: vec![] }.density(self.inst);
                    let r = settle(self.inst, k, w, &pls, sd, deadline).ok().flatten();
                    let mut s = self.st.lock().unwrap();
                    s.born.push((true, k, dens, moves, over, r.as_ref().map_or(0.0, |r| r.1), r.as_ref().map_or(0.0, |r| r.0.density(self.inst)), t0.elapsed().as_secs_f32()));
                    if let Some((b, _)) = r { self.add(&mut s, b, i); }
                    continue;
                }
                Job::Start(i) => { let (k, sym) = self.ks[i % self.ks.len()]; match Run::new(self.search, k, self.seed * 1000 + i as u64, 0.0, None, sym) { Ok(mut r) => { r.id = i; (r, 0, self.probe * (r_scale(self.inst, k))) }, Err(_) => continue } }
                Job::Explore(r, l, t) => { let f = if t == self.probe * (1u32 << l) as f32 { r_scale(self.inst, r.k) } else { 1.0 }; (r, l, t * f) }
            };
            let t0 = Instant::now();
            let go = t.min(left() - 0.7);
            let c = sparrow::prof::now();
            if go > 0.0 && r.explore(t0, t0 + secs(go)).is_err() { continue; }
            sparrow::prof::add(12, c);
            let b = r.block().map(|b| crate::compact::compact_with(self.inst, &b, deadline, crate::compact::Opt { sym: true, ..Default::default() }));
            let mut s = self.st.lock().unwrap();
            if l == 0 && t - go <= 0.3 { s.born.push((false, r.k, 0.0, 0, 0, 0.0, b.as_ref().map_or(0.0, |b| b.density(self.inst)), t0.elapsed().as_secs_f32())); }
            if let Some(b) = &b { self.add(&mut s, b.clone(), r.id); }
            if t - go > 0.3 { s.paused.push((r, l, t - go)); } else {
                while s.rungs.len() <= l { s.rungs.push(vec![]); }
                s.rungs[l].push(Entry { run: Some(r), dens: b.map_or(0.0, |b| b.density(self.inst)) });
            }
        });
    }

    fn slice(&self, k: usize) -> f32 { 5.0 * r_scale(self.inst, k) }

    fn sort(&self, s: &mut ArenaState<'a>) { s.blocks.sort_by(|x, y| y.b.density(self.inst).total_cmp(&x.b.density(self.inst))); }

    /// One line per start: a later, denser block of the same start replaces the earlier one
    fn add(&self, s: &mut ArenaState<'a>, b: Block, id: usize) {
        match s.blocks.iter_mut().find(|l| l.id == id) {
            Some(l) => if b.density(self.inst) > l.b.density(self.inst) { l.b = b; },
            None => s.blocks.push(Line { b, secs: 0.0, busy: 0, id, of: None }),
        }
        self.sort(s);
        let d = s.blocks[0].b.density(self.inst);
        if s.trace.last().is_none_or(|t| d > t.1 + 1e-6) { s.trace.push((Instant::now(), d)); }
        if s.blocks.len() > 4 * self.th.max(6) { let n = 4 * self.th.max(6); s.blocks.truncate(n); }
    }

    /// The blocks by density; doubled ones only once they are better than their originals
    pub fn blocks(&self) -> Vec<Block> {
        let s = self.st.lock().unwrap();
        let new = |l: &Line| l.of.is_none_or(|o| s.blocks.iter().find(|p| p.id == o).is_none_or(|p| l.b.density(self.inst) > p.b.density(self.inst) + 1e-6));
        s.blocks.iter().filter(|l| new(l)).map(|b| b.b.clone()).collect()
    }
    pub fn stats(&self) -> String { let s = self.st.lock().unwrap(); format!("starts {} levels {:?} hops {} gained {}{}", s.starts, s.rungs.iter().map(|r| r.len()).collect::<Vec<_>>(), s.refined, s.gained, if s.twice.0 > 0 { format!(", doubled {} gained {}", s.twice.0, s.twice.1) } else { String::new() }) }
}

/// Larger blocks need longer to show their quality
fn r_scale(inst: &Inst, k: usize) -> f32 { ((inst.pieces.iter().map(|p| p.qty).sum::<usize>() * k) as f32 / 50.0).clamp(0.5, 2.5) }

#[cfg(test)]
mod tests {
    use super::*;
    use crate::compact::{compact_with, forces, is_sym, Opt};
    use crate::fix::tests::{inst, layout};
    use rand::rngs::SmallRng;

    /// A compacted symmetric block of real pieces
    fn block(t: &Inst, seed: u64) -> Block {
        let (mut p, w) = layout(t, &mut SmallRng::seed_from_u64(seed), 0.4);
        let (w, h) = (2.0 * w as f32, (t.w - 0.02) as f32);
        for i in 0..p.len() { let (x, y) = p[i].1.translation(); p.push((p[i].0, DTransformation::new(if p[i].1.rotation() > 1.0 { 0.0 } else { std::f32::consts::PI }, (w - x, h - y)))); }
        compact_with(t, &Block { k: 2, w, pls: p }, Instant::now() + std::time::Duration::from_secs(20), Opt { sym: true, ..Default::default() })
    }

    /// Twice the pattern: same density, still symmetric, no new overlaps, nothing to gain by compaction alone, half of the force in every copy
    #[test]
    fn doubled() {
        let t = inst("real100/real_000.json");
        for seed in 1..4 {
            let b = block(&t, seed); let d = b.double();
            assert!(d.k == 2 * b.k && d.pls.len() == 2 * b.pls.len() && (d.density(&t) - b.density(&t)).abs() < 1e-6);
            assert!(is_sym(&t, &b) && is_sym(&t, &d));
            assert!(crate::compact::overlap(&t, &d) < 3e-3, "{}", crate::compact::overlap(&t, &d));
            let c = compact_with(&t, &d, Instant::now() + std::time::Duration::from_secs(20), Opt { sym: true, ..Default::default() });
            assert!(is_sym(&t, &c) && c.w <= d.w && c.w > d.w * 0.995, "{} -> {}", d.w, c.w);
        }
    }

    /// Taking out a piece without force (and its image) does not let the period shrink, taking out some piece with force does
    #[test]
    fn force() {
        let t = inst("real100/real_000.json");
        let r = crate::par(3, |seed| {
            let (mut none, mut most) = (0, 0.0f32);
            let b = block(&t, seed as u64 + 1);
            let f = forces(&t, &b, true).unwrap();
            assert!(f.len() == b.pls.len() && f.iter().cloned().fold(0.0, f64::max) > 0.1);
            let h = b.pls.len() / 2;
            for i in 0..h {
                let j = (0..2 * h).filter(|j| *j != i && b.pls[*j].0 == b.pls[i].0).min_by(|a, c| { let d = |j: usize| { let (p, q) = (b.pls[i].1.translation(), b.pls[j].1.translation()); let x = p.0 + q.0; (x - (x / b.w).round() * b.w).abs() + ((t.w - 0.02) as f32 - p.1 - q.1).abs() }; d(*a).total_cmp(&d(*c)) }).unwrap();
                assert!((f[i] - f[j]).abs() < 1e-9);
                let q = Block { pls: (0..2 * h).filter(|k| *k != i && *k != j).map(|k| b.pls[k]).collect(), ..b.clone() };
                let d = b.w - compact_with(&t, &q, Instant::now() + std::time::Duration::from_secs(5), Opt { sym: true, tr0: 0.2, tr1: 0.1, ..Default::default() }).w;
                if f[i] < 1e-3 { none += 1; assert!(d < 0.1, "piece {i} carries {:.5} but the period gets {d} shorter without it", f[i]); } else { most = most.max(d); }
            }
            (none, most)
        });
        let (none, most) = r.iter().fold((0, 0.0f32), |a, b| (a.0 + b.0, a.1.max(b.1)));
        assert!(none > 5 && most > 0.2, "{none} pieces without force, best gain {most}");
    }

    /// A block from the grid search has no overlaps, is symmetric and complete
    #[test]
    fn from_grid() {
        let t = inst("real100/real_000.json");
        let m = crate::grid::Maps::new(&t, 4.0, 10.0, 4).unwrap();
        let (t0, s) = (Instant::now(), std::time::Duration::from_secs_f32);
        let (w, p, _, over) = crate::grid::start(&t, &m, 2, 0.76, 0.003, 1, t0 + s(1.0), (60.0, 3.0));
        let (b, grow) = settle(&t, 2, w, &p, 1, t0 + s(20.0)).unwrap().unwrap();
        println!("SETTLE period {w:.0}, {over} cells covered twice, grown {grow:.3}, density {:.4} in {:.1} s", b.density(&t), t0.elapsed().as_secs_f32());
        assert!(crate::compact::overlap(&t, &b) < 3e-3 && is_sym(&t, &b));
        for (i, q) in t.pieces.iter().enumerate() { assert_eq!(b.pls.iter().filter(|p| p.0 == i).count(), 2 * q.qty); }
    }

    /// The race with starts from the grid only: every block is complete, symmetric and free of overlaps, also after the hops
    #[test]
    fn grid_race() {
        let t = inst("real100/real_007.json");
        let (t0, s) = (Instant::now(), std::time::Duration::from_secs_f32);
        let mut a = Arena::new(&t, None, vec![(2, true), (4, true)], 1, 0.5, t0 + s(4.0), t0 + s(7.0), 2);
        a.cells = Cells { share: 1.0, ..a.cells }; a.maps = crate::grid::Maps::new(&t, 4.0, 10.0, 4);
        a.advance(2, t0 + s(4.5)); a.advance(2, t0 + s(7.0));
        let (b, born) = (a.blocks(), a.born());
        println!("RACE {born:?} best {:.4}", b[0].density(&t));
        assert!(born.len() > 1 && born.iter().all(|x| x.0 && x.3 > 0) && !b.is_empty());
        for b in &b { assert!(is_sym(&t, b) && crate::compact::overlap(&t, b) < 3e-3); for (i, q) in t.pieces.iter().enumerate() { assert_eq!(b.pls.iter().filter(|p| p.0 == i).count(), b.k * q.qty); } }
    }

    /// A block of one type only (its largest piece, one per set) in several sizes: complete, symmetric and free of overlaps
    #[test]
    fn one_type() {
        let s = std::time::Duration::from_secs_f32;
        for name in ["real_007", "real_000"] {
            let mut j: serde_json::Value = serde_json::from_str(&std::fs::read_to_string(format!("{}/../data/real100/{name}.json", env!("CARGO_MANIFEST_DIR"))).unwrap()).unwrap();
            let full = inst(&format!("real100/{name}.json"));
            let i = (0..full.pieces.len()).max_by(|a, b| full.items[*a].shape_cd().area().total_cmp(&full.items[*b].shape_cd().area())).unwrap();
            let mut p = j["pieces"][i].clone(); p["quantity"] = 1.into(); j["pieces"] = serde_json::Value::Array(vec![p]);
            let f = std::env::temp_dir().join(format!("one_type_{}_{name}.json", std::process::id()));
            std::fs::write(&f, j.to_string()).unwrap();
            let t = Inst::load_rot(f.to_str().unwrap(), Some(vec![0.0, 180.0])).unwrap(); std::fs::remove_file(&f).unwrap();
            let kmin = ((t.min_w as f64 / (t.set_area / t.w * 1.12)).ceil() as usize).max(1);
            let t0 = Instant::now();
            let a = Arena::new(&t, None, crate::block_mix("0,2,4,6", kmin).unwrap(), 1, 0.3, t0 + s(2.0), t0 + s(4.0), 2);
            a.advance(2, t0 + s(2.5)); a.advance(2, t0 + s(4.0));
            let b = a.blocks();
            println!("ONE {name} {}", b.iter().map(|b| format!("k{} {:.4}", b.k, b.density(&t))).collect::<Vec<_>>().join(", "));
            assert!(!b.is_empty());
            for b in &b { assert!(is_sym(&t, b) && b.pls.len() == b.k && crate::compact::overlap(&t, b) < 3e-3); }
        }
    }

    /// The pieces keep their order when the period changes: `hop_with` finds the piece it aims at by its place
    #[test]
    fn order() {
        let t = inst("real100/real_000.json");
        let b = block(&t, 1).double();
        let per = Period::new(b.w, t.dmax + 2.0).with_sym((t.w - 2.0 * crate::inst::PAD) as f32);
        let mut prob = SPProblem::new(t.sp(b.k, per.container_width())).unwrap();
        for &(item_idx, dt) in &b.pls { let (x, y) = dt.translation(); prob.place_item(SPPlacement { item_idx, d_transf: per.wrap(DTransformation::new(dt.rotation(), (x + per.m, y))) }); }
        let mut sc = DEFAULT_SPARROW_CONFIG.expl_cfg.separator_config; sc.n_workers = 1;
        let mut sep = Separator::new_periodic(prob, Xoshiro256PlusPlus::seed_from_u64(1), sc, Some(per));
        for (w, split) in [(1.01, 0.3), (1.02, 0.9)] {
            sep.change_period(b.w * w, b.w * split).unwrap();
            let v: Vec<Pl> = sep.prob.layout().placed_items().values().map(|p| (p.item().idx(), p.d_transf())).collect();
            assert_eq!(v.len(), b.pls.len());
            for (a, c) in v.iter().zip(&b.pls) { assert!(a.0 == c.0 && a.1.rotation() == c.1.rotation() && a.1.translation().1 == c.1.translation().1); }
        }
    }
}
