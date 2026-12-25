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

impl Block { pub fn density(&self, i: &Inst) -> f64 { self.k as f64 * i.set_area / (self.w as f64 * i.w) } }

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
        let sym_h = if sym && inst.half_turn() && init.is_none() { (inst.w - 2.0 * crate::inst::PAD) as f32 } else { 0.0 };
        let (w0, pls) = match init {
            None if sym_h > 0.0 && k % 2 == 1 => { // pieces that occur twice form symmetric pairs, the odd one of each type is free
                let mut half: Vec<usize> = vec![]; let mut odd: Vec<usize> = vec![];
                for (i, p) in inst.pieces.iter().enumerate() { let q = p.qty * k; half.extend(std::iter::repeat_n(i, q / 2)); if q % 2 == 1 { odd.push(i); } }
                // random start: an overlapping layout at a relaxed period that the separator untangles
                let w = ((inst.set_area * k as f64 / inst.w) as f32 * 1.35).max(min_w);
                let mut put = |i: usize| (i, sparrow::sample::uniform_sampler::convert_sample_to_closest_feasible(DTransformation::new(rng.random_range(0.0..6.28), (rng.random_range(0.0..w), rng.random_range(0.0..sym_h))), &inst.items[i]));
                let a: Vec<Pl> = half.into_iter().map(&mut put).map(|p| crate::global::clamp_y(inst, p)).collect();
                let img: Vec<Pl> = a.iter().map(|(i, dt)| { let (x, y) = dt.translation(); (*i, DTransformation::new(dt.rotation() + std::f32::consts::PI, (-x, sym_h - y))) }).collect();
                let o: Vec<Pl> = odd.into_iter().map(&mut put).map(|p| crate::global::clamp_y(inst, p)).collect();
                (w, [a, img, o].concat())
            }
            None if sym_h > 0.0 => { // half of the sets from LBF, the other half is their image
                let lbf = LBFBuilder::new(inst.sp(k / 2, (inst.set_area * (k / 2) as f64 / inst.w) as f32), Xoshiro256PlusPlus::seed_from_u64(rng.random()), LBF_SAMPLE_CONFIG)?.construct()?.prob;
                let half: Vec<Pl> = lbf.layout().placed_items().values().map(|pi| (pi.item().idx(), pi.d_transf())).collect();
                let img = half.iter().map(|(i, dt)| { let (x, y) = dt.translation(); (*i, DTransformation::new(dt.rotation() + std::f32::consts::PI, (-x, sym_h - y))) }).collect::<Vec<_>>();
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
        let sep = Separator::new_periodic(prob, Xoshiro256PlusPlus::seed_from_u64(rng.random()), sc, Some(per));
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
/// flip: share of moves that turn one or two pieces in place
#[derive(Clone, Copy, Debug)]
pub struct Hop { pub lo: f32, pub hi: f32, pub retry: f32, pub swap: f64, pub flip: f64, pub temp: f32, /* leftover overlaps up to this depth (mm) go to the linear programme */ pub deep: f64, pub tr1: f64, /* separation gives up after this many iterations without progress */ pub pat: usize, /* keep symmetric blocks symmetric */ pub sym: bool, /* share of the pieces re-placed by one move */ pub size: (f32, f32), /* share of the re-placements around an empty spot */ pub hole: f64, /* symmetric exchange */ pub xch: f64, /* small piece into an empty spot */ pub fill: f64, /* share of moves that push the pieces around an empty spot away and put a piece there */ pub dig: f64, pub lazy: f64, pub ltol: f64, pub tr0: f64, pub rf: f64, /* tolerance grows by this factor per 100 tries without a better block, up to `tmax` */ pub grow: f32, pub tmax: f32, /* chance to go back to the best block after a rejected move */ pub back: f64 }
impl Default for Hop { fn default() -> Self { Hop { lo: 0.0, hi: 0.02, retry: 0.02, swap: 0.15, flip: 0.3, temp: 0.002, deep: 0.0, tr1: 0.1, pat: 15, sym: true, size: (0.04, 0.15), hole: 0.5, xch: 0.4, fill: 0.0, dig: 0.0, lazy: 0.0, ltol: 1e-2, tr0: 8.0, rf: 1.5, grow: 0.0, tmax: 0.02, back: 0.05 } } }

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
    let opt_mode = sym && sparrow::sample::opt();
    let guided = sym && (sparrow::sample::quick() || sparrow::sample::opt());
    let relocate_p = if inst.rots.is_empty() { 0.15 } else { 0.32 };
    let mut weights: Option<Vec<f64>> = None;
    let mut since = 0u32; // tries since the last better block
    while Instant::now() < deadline {
        since += 1;
        let temp = (h.temp * (1.0 + h.grow * since as f32 / 100.0)).min(h.tmax);
        let u: f64 = rng.random();
        let relocate = guided && rng.random_bool(relocate_p);
        let mv = if relocate { 3 } else if u < h.flip { 2 } else if u < h.flip + if sym { h.xch } else { h.swap } { 1 } else if sym && u < h.flip + h.xch + h.fill + h.dig { 3 } else { 0 };
        tries[mv] += 1;
        let t1 = Instant::now();
        let (per, mut sep) = if sparrow::sample::opt() {
            // Directly build `prob` at the widened period to avoid creating + rebuilding CDE & tracker twice.
            let split = rng.random_range(0.0..cur.w);
            let new_w = cur.w * (1.0 + rng.random_range(h.lo..h.hi));
            let delta = new_w - cur.w;
            let s = split.min(cur.w - split);
            let per = Period::new(new_w, inst.dmax + 2.0).with_sym(sym_h);
            let mut prob = SPProblem::new(inst.sp(cur.k, per.container_width()))?;
            for &(item_idx, dt) in &cur.pls {
                let (x, y) = dt.translation();
                let u0 = x.rem_euclid(cur.w);
                let u = if sym_h > 0.0 {
                    if u0 > cur.w - s { u0 + delta } else if u0 > s { u0 + delta * 0.5 } else { u0 }
                } else if u0 > split { u0 + delta } else { u0 };
                prob.place_item(SPPlacement { item_idx, d_transf: per.wrap(DTransformation::new(dt.rotation(), (per.m + u, y))) });
            }
            let sep = Separator::new_periodic(prob, Xoshiro256PlusPlus::seed_from_u64(rng.random()), sc, Some(per));
            (per, sep)
        } else {
            let per = Period::new(cur.w, inst.dmax + 2.0).with_sym(sym_h);
            let mut prob = SPProblem::new(inst.sp(cur.k, per.container_width()))?;
            for &(item_idx, dt) in &cur.pls {
                let (x, y) = dt.translation();
                prob.place_item(SPPlacement { item_idx, d_transf: per.wrap(DTransformation::new(dt.rotation(), (x + per.m, y))) });
            }
            let mut sep = Separator::new_periodic(prob, Xoshiro256PlusPlus::seed_from_u64(rng.random()), sc, Some(per));
            let split = rng.random_range(0.0..cur.w);
            sep.change_period(cur.w * (1.0 + rng.random_range(h.lo..h.hi)), split)?;
            (per, sep)
        };
        match mv {
            _ if relocate => {
                let prices = weights.get_or_insert_with(|| crate::compact::pressure(inst, &cur));
                let mut draw = rng.random::<f64>() * prices.iter().sum::<f64>();
                if let Some(i) = prices.iter().position(|price| { draw -= price; draw < 0.0 }) {
                    crate::global::relocate_pair(inst, &mut sep, cur.pls[i]);
                } else {
                    crate::global::fill_sym(inst, &mut sep);
                }
            }
            0 => if sym { crate::global::lns_sym_with(inst, &mut sep, h.size.0, h.size.1, h.hole) } else { crate::global::lns(inst, &mut sep) },
            1 => if sym { crate::global::exchange_sym(inst, &mut sep) } else { disrupt_solution(&mut sep, &cfg.expl_cfg) },
            3 => if h.dig > 0.0 { crate::global::dig_sym(inst, &mut sep) } else { crate::global::fill_sym(inst, &mut sep) },
            _ => for _ in 0..rng.random_range(1..=2) {
                let i = rng.random_range(0..sep.prob.layout().placed_items().len());
                let (pk, idx, dt) = sep.prob.layout().placed_items().iter().nth(i).map(|(k, p)| (k, p.item().idx(), p.d_transf())).unwrap();
                let to = crate::global::turn_in_place(inst, idx, dt, per.container_width(), &mut rng);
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
        let o = crate::compact::Opt { goal: (cur.w * (1.0 + temp)) as f64, tr1: h.tr1, sym, lazy: h.lazy, ltol: h.ltol, tr0: h.tr0, rf: h.rf, ..Default::default() };
        let b = if clean { crate::compact::compact_with(inst, &raw, deadline, o) } else {
            let b = crate::compact::compact_with(inst, &raw, deadline, crate::compact::Opt { deep: h.deep, ..o });
            if b.pls == raw.pls && b.w == raw.w { t_cmp += t2.elapsed().as_secs_f32(); continue; } // overlaps stayed
            ok[mv] += 1; b
        };
        t_cmp += t2.elapsed().as_secs_f32();
        let mut b = b;
        if opt_mode && b.w < best.w * 1.0003 && (b.w - best.w).abs() > 1e-3 && Instant::now() < deadline {
            // Fast polish pass so genuinely new near-best/winning blocks never keep uncompacted slack.
            b = crate::compact::compact_with(inst, &b, deadline, crate::compact::Opt {
                tr0: 1.5, tr1: 0.004, sym, ltol: 1e-3, ..Default::default()
            });
        }
        if b.w < best.w - 1e-3 { up[mv] += 1; best = b.clone(); since = 0; }
        if b.w < cur.w * (1.0 + temp * rng.random::<f32>()) {
            cur = b;
            weights = None;
        } else if rng.random_bool(h.back) {
            cur = best.clone();
            weights = None;
        }
    }
    if std::env::var("CMPLOG").is_ok() { eprintln!("HOP k{} {:.2} -> {:.2} tries {tries:?} separated {ok:?} better {up:?} secs separated {t_ok:.1} failed {t_fail:.1} compaction {t_cmp:.1}", init.k, init.density(inst) * 100.0, best.density(inst) * 100.0); }
    Ok(best)
}

/// Two copies side by side as one block: the same density, but the copies may now develop differently
pub fn double(b: &Block) -> Block {
    let two = |d: f32| b.pls.iter().map(move |(i, dt)| { let (x, y) = dt.translation(); (*i, DTransformation::new(dt.rotation(), (x + d, y))) });
    Block { k: 2 * b.k, w: 2.0 * b.w, pls: two(0.0).chain(two(b.w)).collect() }
}

/// Asynchronous successive halving over an unlimited stream of independent starts. A start is judged by its COMPACTED block after a short
/// probe (raw density in the first seconds says nothing about the end result); the best third at every level is resumed for twice as long.
/// After `hop_at` no new starts are made: the leading blocks are improved by hopping (`hop_with`) in short slices, and the number of blocks that
/// still get slices shrinks until `end`. Work can be paused at any deadline and resumed later.
pub struct Arena<'a> {
    inst: &'a Inst, search: &'a Inst, ks: Vec<(usize, bool)>, seed: u64, probe: f32, hop_at: Instant, end: Instant, th: usize, free: f32, /** a block with this many slices without gain makes room for the next one, then for new starts (0: never) */ tired: usize,
    st: std::sync::Mutex<ArenaState<'a>>,
}
struct Entry<'a> { run: Option<Run<'a>>, dens: f64 }
#[derive(Default)]
struct ArenaState<'a> { rungs: Vec<Vec<Entry<'a>>>, paused: Vec<(Run<'a>, usize, f32)>, blocks: Vec<Line>, starts: usize, refined: usize, gained: usize, doubled_id: Option<usize> }
/// A block with the hopping time spent on it and the number of threads working on it now; `id` stays the same while the block is improved
struct Line { b: Block, secs: f32, busy: usize, id: usize, /** slices since the last real gain */ dry: usize }
enum Job<'a> { Explore(Run<'a>, usize, f32), Start(usize), Hop(Block, usize, u64, usize) }

impl<'a> Arena<'a> {
    pub fn new(inst: &'a Inst, coarse: Option<&'a Inst>, ks: Vec<(usize, bool)>, seed: u64, probe: f32, hop_at: Instant, end: Instant, th: usize) -> Self {
        Arena { inst, search: coarse.unwrap_or(inst), ks, seed, probe, hop_at, end, th, free: std::env::var("FREEAT").ok().and_then(|v| v.parse().ok()).unwrap_or(2.0), tired: std::env::var("TIRED").ok().and_then(|v| v.parse().ok()).unwrap_or(0), st: Default::default() }
    }

    fn pick(&self) -> Job<'a> {
        let mut g = self.st.lock().unwrap();
        let s = &mut *g;
        let now = Instant::now();
        if now >= self.hop_at && !s.blocks.is_empty() {
            s.rungs.clear(); s.paused.clear();
            if sparrow::sample::opt() && !self.inst.rots.is_empty() && s.blocks[0].dry >= 2 {
                let per_set: usize = self.inst.pieces.iter().map(|p| p.qty).sum();
                let max_pieces = if self.inst.rots.is_empty() { 72 } else { 96 };
                let n_cap = (self.inst.l * self.inst.w / self.inst.set_area).floor() as usize;
                let lead_k = s.blocks[0].b.k;
                let lead_id = s.blocks[0].id;
                let lead_d = s.blocks[0].b.density(self.inst);
                let want_double = lead_k <= 2
                    && 2 * lead_k <= n_cap
                    && 2 * lead_k * per_set <= max_pieces
                    && s.doubled_id != Some(lead_id)
                    && s.blocks.iter().all(|l| l.b.k != 2 * lead_k || l.b.density(self.inst) + 0.0015 < lead_d);
                if want_double {
                    let db = double(&s.blocks[0].b);
                    let id = 1_000_000 + s.starts + s.blocks.len();
                    s.doubled_id = Some(lead_id);
                    s.blocks.push(Line { b: db, secs: 0.0, busy: 0, id, dry: 0 });
                    self.sort(s);
                }
            }
            let p = (now - self.hop_at).as_secs_f32() / (self.end - self.hop_at).as_secs_f32().max(1e-3);
            let mut m = ((3 * self.th) as f32 * (1.0 - 1.3 * p)).max(2.0) as usize; // blocks are kept sorted
            if sparrow::sample::quick() {
                // Spend more of the final slices on the leader, especially
                // when the next block is far behind.
                let lead = s.blocks[0].b.density(self.inst);
                m = m.min(s.blocks.iter().take_while(|l| l.b.density(self.inst) + 0.012 > lead).count());
                if p > 0.55 { m = m.min(self.th.max(1)); }
            } else if sparrow::sample::opt() && !self.inst.rots.is_empty() {
                let lead = s.blocks[0].b.density(self.inst);
                m = m.min(s.blocks.iter().take_while(|l| l.b.density(self.inst) + 0.012 > lead).count()).max(1);
                if p > 0.55 { m = m.min(self.th.max(1)); }
            }
            let tired = if self.tired > 0 && p <= 0.9 { self.tired } else { usize::MAX };
            let picked = s.blocks.iter_mut().filter(|l| l.dry < tired).take(m)
                .min_by(|a, b| (a.secs + 1e3 * a.busy as f32).total_cmp(&(b.secs + 1e3 * b.busy as f32)));
            if let Some(l) = picked && (tired == usize::MAX || l.busy == 0) {
                l.busy += 1; s.refined += 1;
                return Job::Hop(l.b.clone(), l.id, self.seed * 7000 + s.refined as u64, l.dry);
            }
            s.starts += 1;
            return Job::Start(s.starts - 1);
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
        Job::Start(s.starts - 1)
    }

    pub fn advance(&self, th: usize, deadline: Instant) {
        let secs = |t: f32| std::time::Duration::from_secs_f32(t.max(0.0));
        let left = || deadline.saturating_duration_since(Instant::now()).as_secs_f32();
        crate::par(th, |_| while left() > 1.0 {
            let (mut r, l, t) = match self.pick() {
                Job::Hop(b, id, sd, dry) => {
                    let t = self.slice(b.k).min(left() - 0.7);
                    // symmetric blocks have half the variables; near the end the symmetry is given up for the last bit
                    let p = 1.0 - self.end.saturating_duration_since(Instant::now()).as_secs_f32() / (self.end - self.hop_at).as_secs_f32().max(1e-3);
                    let mut h = Hop { sym: p < self.free, ..Hop::default() };
                    if sparrow::sample::quick() {
                        h.tr1 = 0.55;
                        h.lazy = 0.08;
                        h.ltol = 0.05;
                        h.grow = 2.0;
                        h.tmax = 0.008;
                    } else if sparrow::sample::opt() {
                        // With zero-alloc compaction, tight compaction removes evaluation noise
                        // when ranking basin-hopping candidates for both discrete and free rotation.
                        h.tr1 = if self.inst.rots.is_empty() { 0.1 } else { 0.08 };
                        h.lazy = 0.0;
                        h.ltol = 0.01;
                        if self.inst.rots.is_empty() {
                            h.grow = 1.0;
                            h.tmax = 0.006;
                        } else {
                            h.grow = 2.0;
                            h.tmax = 0.008;
                        }
                        if !self.inst.rots.is_empty() && dry >= 2 {
                            // Stagnant local basin (45° fast NFP+lp2): escalate perturbation & uphill acceptance to jump ridges.
                            h.size = (0.07, 0.24);
                            h.hi = 0.03;
                            h.temp = 0.0035;
                            h.tmax = 0.012;
                            h.back = 0.02;
                        }
                    }
                    let n = hop_with(self.inst, &b, sd, Instant::now() + secs(t), h);
                    let mut s = self.st.lock().unwrap();
                    if let Some(l) = s.blocks.iter_mut().find(|l| l.id == id) {
                        l.busy -= 1; l.secs += t; l.dry += 1;
                        if let Ok(n) = n && n.density(self.inst) > l.b.density(self.inst) + 1e-6 { if n.density(self.inst) > l.b.density(self.inst) + 2e-4 { l.dry = 0; } l.b = n; s.gained += 1; }
                    }
                    self.sort(&mut s);
                    continue;
                }
                Job::Start(i) => {
                    let (k, sym) = self.ks[i % self.ks.len()];
                    let search = if i % 2 == 0 || self.inst.rots.is_empty() { self.search } else { self.inst };
                    match Run::new(search, k, self.seed * 1000 + i as u64, 0.0, None, sym) { Ok(mut r) => { r.id = i; (r, 0, self.probe * (r_scale(self.inst, k))) }, Err(_) => continue }
                }
                Job::Explore(r, l, t) => { let f = if t == self.probe * (1u32 << l) as f32 { r_scale(self.inst, r.k) } else { 1.0 }; (r, l, t * f) }
            };
            let t0 = Instant::now();
            let go = t.min(left() - 0.7);
            if go > 0.0 && r.explore(t0, t0 + secs(go)).is_err() { continue; }
            let b = r.block().map(|b| crate::compact::compact_with(self.inst, &b, deadline, crate::compact::Opt { sym: true, ..Default::default() }));
            let mut s = self.st.lock().unwrap();
            if let Some(b) = &b { self.add(&mut s, b.clone(), r.id); }
            if t - go > 0.3 { s.paused.push((r, l, t - go)); } else {
                while s.rungs.len() <= l { s.rungs.push(vec![]); }
                s.rungs[l].push(Entry { run: Some(r), dens: b.map_or(0.0, |b| b.density(self.inst)) });
            }
        });
    }

    fn slice(&self, k: usize) -> f32 {
        5.0 * r_scale(self.inst, k)
    }

    fn sort(&self, s: &mut ArenaState<'a>) { s.blocks.sort_by(|x, y| y.b.density(self.inst).total_cmp(&x.b.density(self.inst))); }

    /// One line per start: a later, denser block of the same start replaces the earlier one
    fn add(&self, s: &mut ArenaState<'a>, b: Block, id: usize) {
        match s.blocks.iter_mut().find(|l| l.id == id) {
            Some(l) => if b.density(self.inst) > l.b.density(self.inst) { l.b = b; },
            None => s.blocks.push(Line { b, secs: 0.0, busy: 0, id, dry: 0 }),
        }
        self.sort(s);
        if s.blocks.len() > 4 * self.th.max(6) { let n = 4 * self.th.max(6); s.blocks.truncate(n); }
    }

    pub fn blocks(&self) -> Vec<Block> { self.st.lock().unwrap().blocks.iter().map(|b| b.b.clone()).collect() }
    pub fn hops(&self) -> usize { self.st.lock().unwrap().refined }
    pub fn stats(&self) -> String { let s = self.st.lock().unwrap(); format!("starts {} levels {:?} hops {} gained {}", s.starts, s.rungs.iter().map(|r| r.len()).collect::<Vec<_>>(), s.refined, s.gained) }
}

/// Larger blocks need longer to show their quality
fn r_scale(inst: &Inst, k: usize) -> f32 { ((inst.pieces.iter().map(|p| p.qty).sum::<usize>() * k) as f32 / 50.0).clamp(0.5, 2.5) }
