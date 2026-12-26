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

/// CUTW: how many mm of period per garment set one mm of loss at the best cut is worth
fn cutw() -> f32 { static W: std::sync::OnceLock<f32> = std::sync::OnceLock::new(); *W.get_or_init(|| std::env::var("CUTW").ok().and_then(|v| v.parse().ok()).unwrap_or(0.0)) }
impl Block {
    /// Width with a charge for the fabric lost where the pattern is cut. Only for blocks nearly dense enough for one more set than they hold with ease:
    /// of two such blocks the one with the straighter cut wins that set more often.
    pub fn charged(&self, i: &Inst) -> f32 {
        let per = self.w / self.k as f32; let l = i.inner_l();
        if cutw() == 0.0 { return self.w; }
        let m = (l / per * 0.993).floor() + 1.0;
        let near = ((1.01 - m * per / l) / 0.005).clamp(0.0, 1.0);
        if near == 0.0 { return self.w; }
        let c = crate::ends::cuts(i, self, m as usize); if c.is_empty() { return self.w; }
        self.w + cutw() * near * (c[0].0 - m * per).max(0.0) * self.k as f32 / m
    }
    /// Density with that charge
    pub fn worth(&self, i: &Inst) -> f64 { self.density(i) * (self.w / self.charged(i)) as f64 }
}
impl Block { pub fn density(&self, i: &Inst) -> f64 { self.k as f64 * i.set_area / (self.w as f64 * i.wr) } }

pub fn until(t: Instant) -> BasicTerminator { BasicTerminator { timeout: Some(t) } }

// dev: best block at the times (s) given in CKPT, to learn how early the final quality shows
thread_local! { pub static CK: std::cell::RefCell<Vec<Block>> = const { std::cell::RefCell::new(vec![]) }; }

pub fn solve_block(inst: &Inst, k: usize, seed: u64, deadline: Instant, target_w: f32, init: Option<&Block>, expl: f32) -> Result<Block> { solve_block_sym(inst, k, seed, deadline, target_w, init, expl, false) }

/// A block search that can be paused and resumed
pub struct Run<'a> {
    inst: &'a Inst, pub k: usize, pub id: usize, rng: Xoshiro256PlusPlus, sep: Separator, best: (SPSolution, Period), feas: bool,
    pool: Vec<(SPSolution, f32)>, step: f32, sym_h: f32, lns_p: f64, target_w: f32, done: bool,
    /** small piece types still left out, and the period at which they come in */ out: Vec<usize>, w_in: f32,
}

impl<'a> Run<'a> {
    pub fn new(inst: &'a Inst, k: usize, seed: u64, target_w: f32, init: Option<&Block>, sym: bool) -> Result<Self> { Self::new_with(inst, k, seed, target_w, init, sym, false) }

    /// `half`: `init` is a rough start (pieces may overlap) that holds one piece of every symmetric pair
    pub fn new_with(inst: &'a Inst, k: usize, seed: u64, target_w: f32, init: Option<&Block>, sym: bool, half: bool) -> Result<Self> {
        let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
        let cfg = DEFAULT_SPARROW_CONFIG;
        let (whole, own) = (inst, if shared() { inst.clone() } else { inst.own() }); let inst = &own;
        let d = inst.dmax + 2.0;
        let min_w = inst.min_w;
        let sym_h = if sym && (init.is_none() || half) { (inst.w - 2.0 * crate::inst::PAD) as f32 } else { 0.0 };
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
            Some(b) if half => {
                let a: Vec<Pl> = b.pls.iter().map(|(i, d)| crate::global::clamp_y(inst, (*i, sparrow::sample::uniform_sampler::convert_sample_to_closest_feasible(*d, &inst.items[*i])))).collect();
                let img = a.iter().map(|(i, dt)| { let (x, y) = dt.translation(); (*i, DTransformation::new(dt.rotation() + std::f32::consts::PI, (-x, sym_h - y))) }).collect::<Vec<_>>();
                (b.w.max(min_w), [a, img].concat())
            }
            Some(b) => (b.w, b.pls.clone()),
            None => {
                let lbf = LBFBuilder::new(inst.sp(k, (inst.set_area * k as f64 / inst.w) as f32), Xoshiro256PlusPlus::seed_from_u64(rng.random()), LBF_SAMPLE_CONFIG)?.construct()?.prob;
                (lbf.strip_width().max(min_w), lbf.layout().placed_items().values().map(|pi| (pi.item().idx(), pi.d_transf())).collect())
            }
        };
        // BIG=0.12,0.84,0.5: this share of the starts leaves out the pieces below 12 % of the largest one until the period would give a density of 84 %
        let big: Vec<f32> = std::env::var("BIG").map(|v| v.split(',').map(|x| x.parse().unwrap()).collect()).unwrap_or_default();
        let (mut out, mut w_in, mut w0) = (vec![], 0.0, w0);
        let pls = if big.len() == 3 && (init.is_none() || half) && sym_h > 0.0 && k % 2 == 0 && (seed as f32 * 0.618_034).fract() < big[2] {
            let top = inst.items.iter().map(|i| i.area()).fold(0.0, f32::max);
            out = (0..inst.items.len()).filter(|i| inst.pieces[*i].qty > 0 && inst.items[*i].area() < big[0] * top).collect();
            w_in = (inst.set_area * k as f64 / (inst.w * big[1] as f64)) as f32;
            if !out.is_empty() { w0 = w0.max(w_in); }
            pls.into_iter().filter(|p| !out.contains(&p.0)).collect()
        } else { pls };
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
        Ok(Run { inst: whole, k, id: 0, rng, sep, best, feas: false, pool: vec![], step: if init.is_some() && !half { 0.002f32 } else { 0.01 }, sym_h, lns_p, target_w, done: false, out, w_in })
    }

    /// Best block so far (None while the starting layout still overlaps)
    pub fn block(&self) -> Option<Block> {
        let b = &self.best;
        self.feas.then(|| Block { k: self.k, w: b.1.w, pls: b.0.layout_snapshot().placed_items().values().map(|pi| { let (x, y) = pi.d_transf().translation(); (pi.item().idx(), DTransformation::new(pi.d_transf().rotation(), (x - b.1.m, y))) }).collect() })
    }

    /// The small pieces join a finished layout of the large ones: each pair goes where it overlaps least, the largest first
    fn insert_small(&mut self) -> Result<()> {
        let per = self.best.1;
        let mut pls: Vec<Pl> = self.best.0.layout_snapshot().placed_items().values().map(|p| (p.item().idx(), p.d_transf())).collect();
        let mut small: Vec<Pl> = vec![];
        for &i in &self.out { for _ in 0..self.inst.pieces[i].qty * self.k / 2 {
            let dt = sparrow::sample::uniform_sampler::convert_sample_to_closest_feasible(DTransformation::new(self.rng.random_range(0.0..6.28), (per.m + self.rng.random_range(0.0..per.w), self.rng.random_range(0.0..self.sym_h))), &self.inst.items[i]);
            let p = crate::global::clamp_y(self.inst, (i, dt)); small.push((i, per.wrap(p.1)));
        } }
        pls.extend(small.iter().flat_map(|(i, dt)| [(*i, *dt), (*i, per.wrap(per.image(*dt)))]));
        let mut prob = SPProblem::new(self.inst.sp(self.k, per.container_width()))?;
        for (item_idx, d_transf) in pls { prob.place_item(SPPlacement { item_idx, d_transf }); }
        self.sep = Separator::new_periodic(prob, Xoshiro256PlusPlus::seed_from_u64(self.rng.random()), self.sep.config, Some(per));
        small.sort_by(|a, b| self.inst.items[b.0].area().total_cmp(&self.inst.items[a.0].area()));
        crate::global::settle_sym(self.inst, &mut self.sep, &small);
        self.out.clear(); self.pool.clear(); self.step = 0.01;
        Ok(())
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
                self.best = (sol, p);
                if !self.out.is_empty() {
                    let late = start.elapsed().as_secs_f32() > 0.5 * (expl_end - start).as_secs_f32();
                    if p.w <= self.w_in * 1.001 || late { self.insert_small()?; } else {
                        let split = self.rng.random_range(0.0..p.w);
                        self.pool.clear(); self.sep.change_period((p.w * 0.98).max(self.w_in).max(self.inst.min_w), split)?;
                        if self.w_in <= self.inst.min_w && p.w <= self.inst.min_w * 1.001 { self.insert_small()?; }
                    }
                    continue;
                }
                self.feas = true;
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
pub struct Hop { /** an exchange is the best of this many random ones by starting overlap */ pub best_of: usize, /** a rejected try whose block is at most this much longer is followed for `chain` more tries, then judged against the block it came from */ pub kick: f32, pub chain: u32, /** share of the moves that turn a whole region about a point */ pub twist: f64, /** share of the flips and exchanges that take a large piece (over 12 % of the largest) */ pub big: f64, /** a try whose first separation leaves more overlap than this many mean piece areas is given up without a second one */ pub lmax: f32, /** a re-placement that begins with more overlap than this many mean piece areas is not tried at all */ pub emax: f32, pub log: bool, pub lo: f32, pub hi: f32, pub retry: f32, pub swap: f64, pub flip: f64, pub temp: f32, /* leftover overlaps up to this depth (mm) go to the linear programme */ pub deep: f64, pub tr1: f64, /* separation gives up after this many iterations without progress */ pub pat: usize, /* keep symmetric blocks symmetric */ pub sym: bool, /* share of the pieces re-placed by one move */ pub size: (f32, f32), /* share of the re-placements around an empty spot */ pub hole: f64, /* symmetric exchange */ pub xch: f64, /* small piece into an empty spot */ pub fill: f64, /* share of moves that push the pieces around an empty spot away and put a piece there */ pub dig: f64, pub lazy: f64, pub ltol: f64, pub tr0: f64, pub rf: f64, /* tolerance grows by this factor per 100 tries without a better block, up to `tmax` */ pub grow: f32, pub tmax: f32, /* chance to go back to the best block after a rejected move */ pub back: f64, /* dev: stop after this many tries */ pub max_tries: u32, /* dev: every try begins at the first block; prints how often a try succeeds */ pub fixed: bool, /** most positions looked at by the first and by the second separation of a try */ pub cap: (usize, usize), /** the caps double with this chance, again and again: some tries get a lot of time */ pub dbl: f64, /** no polishing of blocks that are no better than the current one */ pub cut: bool, /** samples over the whole block, samples near the piece, descents per move of the separation */ pub smp: (usize, usize, usize) }
impl Default for Hop { fn default() -> Self { Hop { best_of: 1, kick: 0.0, chain: 0, twist: 0.0, big: 0.0, lo: 0.0, hi: 0.02, retry: 0.02, swap: 0.15, flip: 0.3, temp: 0.002, deep: 0.0, tr1: 0.1, pat: 15, sym: true, size: (0.04, 0.15), hole: 0.5, xch: 0.4, fill: 0.0, dig: 0.0, lazy: 0.0, ltol: 1e-2, tr0: 8.0, rf: 1.5, grow: 0.0, tmax: 0.02, back: 0.05, log: false, lmax: f32::MAX, emax: f32::MAX, max_tries: u32::MAX, fixed: false, cap: (usize::MAX, usize::MAX), dbl: 0.0, cut: false, smp: (25, 25, 3) } } }

/// Processor time of this thread
pub fn cpu_secs() -> f64 {
    #[cfg(windows)] unsafe {
        #[link(name = "kernel32")] unsafe extern "system" { fn GetCurrentThread() -> isize; fn GetThreadTimes(h: isize, a: *mut u64, b: *mut u64, k: *mut u64, u: *mut u64) -> i32; }
        let mut t = [0u64; 4]; let p = t.as_mut_ptr();
        GetThreadTimes(GetCurrentThread(), p, p.add(1), p.add(2), p.add(3));
        return (t[2] + t[3]) as f64 * 1e-7;
    }
    #[allow(unreachable_code)] 0.0
}
/// QUICK=1: cheaper steps in the separation and in the compaction, single switches still override
pub fn quick() -> bool { on("QUICK", false) }
impl Hop { pub fn usual() -> Hop { let d = Hop::default(); if quick() { Hop { cut: true, smp: (20, 20, 2), ..d } } else { d } } }

/// NAME=1 or NAME=0 overrides a switch
pub fn on(k: &str, d: bool) -> bool { std::env::var(k).map_or(d, |v| v == "1") }
/// HCAP=40,20: thousands of positions
pub fn caps(d: (usize, usize)) -> (usize, usize) { std::env::var("HCAP").map_or(d, |v| { let v: Vec<f64> = v.split(',').map(|x| x.parse().unwrap()).collect(); ((v[0] * 1e3) as usize, (v[1] * 1e3) as usize) }) }
/// HSMP=25,25,3
pub fn smp(d: (usize, usize, usize)) -> (usize, usize, usize) { std::env::var("HSMP").map_or(d, |v| { let v: Vec<usize> = v.split(',').map(|x| x.parse().unwrap()).collect(); (v[0], v[1], v[2]) }) }
/// SHARED=1: all threads use the same item objects (as before)
fn shared() -> bool { std::env::var("SHARED").is_ok() }

/// LEARN=1: the shares of the kinds of moves follow what pays on this file. Kinds: re-placing a region, exchange and flip of a large piece, exchange and flip of any piece
struct Shares { secs: [f32; 5], better: [f32; 5] }
static SHARES: std::sync::Mutex<Shares> = std::sync::Mutex::new(Shares { secs: [0.0; 5], better: [0.0; 5] });
impl Shares {
    /// Better blocks per second of a kind against all kinds, held near 1 while little is known (three better blocks count as much as the start value)
    fn weights(&self) -> [f64; 5] {
        let all = (self.better.iter().sum::<f32>() + 0.5) / (self.secs.iter().sum::<f32>() + 10.0);
        std::array::from_fn(|i| (((self.better[i] + 3.0) / (self.secs[i] + 3.0 / all) / all) as f64).clamp(0.2, 4.0))
    }
    /// The past fades: half the weight is gone after about 700 tries
    fn note(&mut self, i: usize, secs: f32, better: f32) { for v in self.secs.iter_mut().chain(self.better.iter_mut()) { *v *= 0.999; } self.secs[i] += secs; self.better[i] += better; }
}
pub fn shares() -> String { let s = SHARES.lock().unwrap(); format!("{:.1?}", s.weights()) }

pub fn hop_with(inst: &Inst, init: &Block, seed: u64, deadline: Instant, h: Hop) -> Result<Block> {
    let own; let inst = if shared() { inst } else { own = inst.own(); &own };
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let cfg = DEFAULT_SPARROW_CONFIG;
    let mut sc = cfg.expl_cfg.separator_config;
    (sc.sample_config.n_container_samples, sc.sample_config.n_focussed_samples, sc.sample_config.n_coord_descents) = h.smp; sc.iter_no_imprv_limit = h.pat; sc.strike_limit = 1;
    sc.n_workers = 1; sc.log_level = log::Level::Debug;
    let term = until(deadline);
    let mut lst = DummySolListener {};
    let mut best = init.clone();
    let mut cur = init.clone(); // may be slightly worse than the best
    let (mut t_ok, mut t_fail, mut t_cmp) = (0f32, 0f32, 0f32);
    let (mut tries, mut ok, mut up) = ([0; 5], [0; 5], [0; 5]); // per kind of move: reinsertion, exchange, flip, filling, region turn
    let mut home: Option<(Block, u32)> = None; // the block a followed kick came from, tries left
    let (mut kicks, mut paid) = (0, 0);
    let sym = h.sym && crate::compact::is_sym(inst, init);
    let sym_h = if sym { (inst.w - 2.0 * crate::inst::PAD) as f32 } else { 0.0 };
    let area = (inst.set_area / inst.pieces.iter().map(|p| p.qty).sum::<usize>() as f64) as f32;
    let top = inst.items.iter().map(|i| i.area()).fold(0.0, f32::max);
    let (mut wb, mut wc) = (best.charged(inst), cur.charged(inst)); // widths with the charge for a bad cut
    let mut since = 0u32; // tries since the last better block
    let learn = sym && on("LEARN", false); let mut last: Option<(usize, Instant, i32)> = None; // kind, start and better blocks so far of the running try
    let mut done = 0u32; let mut near = [0u32; 3]; let cpu = cpu_secs();
    while Instant::now() < deadline && done < h.max_tries {
        done += 1;
        since += 1;
        if let Some((i, t, n)) = last.take() { SHARES.lock().unwrap().note(i, t.elapsed().as_secs_f32(), (up.iter().sum::<i32>() - n) as f32); }
        let temp = (h.temp * (1.0 + h.grow * since as f32 / 100.0)).min(h.tmax);
        if home.as_ref().is_some_and(|h| h.1 == 0) { cur = home.take().unwrap().0; wc = cur.charged(inst); } // the kick did not pay
        if let Some(h) = &mut home { h.1 -= 1; }
        let u: f64 = rng.random();
        let kind = learn.then(|| {
            let w = SHARES.lock().unwrap().weights(); let r = 1.0 - h.flip - h.xch;
            let p: [f64; 5] = std::array::from_fn(|i| w[i] * [r, h.xch * h.big, h.flip * h.big, h.xch * (1.0 - h.big), h.flip * (1.0 - h.big)][i]);
            let mut x = u * p.iter().sum::<f64>(); let i = p.iter().position(|q| { x -= q; x < 0.0 }).unwrap_or(0);
            last = Some((i, Instant::now(), up.iter().sum::<i32>())); i
        });
        let mv = if let Some(i) = kind { [0, 1, 2, 1, 2][i] } else if sym && h.twist > 0.0 && rng.random_bool(h.twist) { 4 } else if u < h.flip { 2 } else if u < h.flip + if sym { h.xch } else { h.swap } { 1 } else if sym && u < h.flip + h.xch + h.fill + h.dig { 3 } else { 0 };
        tries[mv] += 1;
        let t1 = Instant::now();
        let tp = sparrow::prof::now();
        let mut sep = if sparrow::sample::opt() { // built at the widened period at once (LVThuc)
            let (seed, split) = (rng.random(), rng.random_range(0.0..cur.w));
            let new_w = cur.w * (1.0 + rng.random_range(h.lo..h.hi));
            let (delta, s) = (new_w - cur.w, split.min(cur.w - split));
            let per = Period::new(new_w, inst.dmax + 2.0).with_sym(sym_h);
            let mut prob = SPProblem::new(inst.sp(cur.k, per.container_width()))?;
            for &(item_idx, dt) in &cur.pls {
                let (x, y) = dt.translation(); let u0 = x.rem_euclid(cur.w);
                let u = if sym_h > 0.0 { if u0 > cur.w - s { u0 + delta } else if u0 > s { u0 + delta * 0.5 } else { u0 } } else if u0 > split { u0 + delta } else { u0 };
                prob.place_item(SPPlacement { item_idx, d_transf: per.wrap(DTransformation::new(dt.rotation(), (per.m + u, y))) });
            }
            Separator::new_periodic(prob, Xoshiro256PlusPlus::seed_from_u64(seed), sc, Some(per))
        } else {
        let per = Period::new(cur.w, inst.dmax + 2.0).with_sym(sym_h);
        let mut prob = SPProblem::new(inst.sp(cur.k, per.container_width()))?;
        for &(item_idx, dt) in &cur.pls {
            let (x, y) = dt.translation();
            prob.place_item(SPPlacement { item_idx, d_transf: per.wrap(DTransformation::new(dt.rotation(), (x + per.m, y))) });
        }
        let mut sep = Separator::new_periodic(prob, Xoshiro256PlusPlus::seed_from_u64(rng.random()), sc, Some(per));
        sparrow::prof::add(13, tp);
        let split = rng.random_range(0.0..cur.w);
        sep.change_period(cur.w * (1.0 + rng.random_range(h.lo..h.hi)), split)?;
            sep
        };
        let largest = match kind { Some(i) => i == 1 || i == 2, None => h.big > 0.0 && rng.random_bool(h.big) };
        match mv {
            0 => if sym { crate::global::lns_sym_with(inst, &mut sep, h.size.0, h.size.1, h.hole) } else { crate::global::lns(inst, &mut sep) },
            1 => if sym { crate::global::exchange_sym(inst, &mut sep, if largest { 0.12 * top } else { 0.0 }, h.best_of) } else { disrupt_solution(&mut sep, &cfg.expl_cfg) },
            4 => crate::global::twist_sym(inst, &mut sep),
            3 => if h.dig > 0.0 { crate::global::dig_sym(inst, &mut sep) } else { crate::global::fill_sym(inst, &mut sep) },
            _ => for _ in 0..rng.random_range(1..=2) {
                let mut i = rng.random_range(0..sep.prob.layout().placed_items().len());
                while largest && inst.items[sep.prob.layout().placed_items().values().nth(i).unwrap().item().idx()].area() <= 0.12 * top { i = rng.random_range(0..sep.prob.layout().placed_items().len()); }
                let (pk, idx, dt) = sep.prob.layout().placed_items().iter().nth(i).map(|(k, p)| (k, p.item().idx(), p.d_transf())).unwrap();
                let c = inst.items[idx].shape_cd().centroid(); // turn about the piece's own centre
                let (a, (x, y)) = (dt.rotation(), dt.translation());
                let (gx, gy) = (c.0 * a.cos() - c.1 * a.sin(), c.0 * a.sin() + c.1 * a.cos());
                let to = DTransformation::new(a + std::f32::consts::PI, (x + 2.0 * gx, y + 2.0 * gy));
                if sym { sep.move_pair(pk, to); } else { sep.move_item(pk, to); }
            },
        }
        let l0 = sep.ct.get_total_loss() / area;
        if mv != 2 && l0 > h.emax { continue; }
        let more = if h.cap.0 < usize::MAX && h.dbl > 0.0 { let mut m = 1; while m < 64 && rng.random_bool(h.dbl) { m *= 2; } m } else { 1 };
        sep.max_evals = h.cap.0.saturating_mul(more);
        let (mut sol, mut ct) = sep.separate(&term, &mut lst);
        let e1 = sep.total_evals;
        let (l1, d1) = (ct.get_total_loss() / area, t1.elapsed().as_secs_f32());
        if l1 > 0.0 && l1 > h.lmax { t_fail += d1; continue; } // hopeless: far from separated
        if ct.get_total_loss() > 0.0 && h.retry > 0.0 && h.deep == 0.0 && h.cap.1 > 0 {
            sep.max_evals = h.cap.1.saturating_mul(more); // nearly there: give it a little more room, the compaction takes it back
            let split = rng.random_range(0.0..cur.w);
            let w = sep.ct.period.unwrap().w * (1.0 + h.retry);
            sep.rollback(&sol, Some(&ct)); sep.change_period(w, split)?;
            (sol, ct) = sep.separate(&term, &mut lst);
        }
        let clean = ct.get_total_loss() == 0.0;
        if h.log { eprintln!("TRY {mv} l0 {l0:.4} l1 {l1:.5} secs {d1:.3} {:.3} {}", t1.elapsed().as_secs_f32() - d1, clean as u8); }
        let sepd = t1.elapsed().as_secs_f32();
        if h.fixed && !clean { println!("T {mv} {l0:.4} {l1:.4} {d1:.4} {sepd:.4} 0 0 9 {e1} {}", sep.total_evals); }
        if !clean && h.deep == 0.0 { t_fail += t1.elapsed().as_secs_f32(); continue; }
        t_ok += t1.elapsed().as_secs_f32();
        if clean { ok[mv] += 1; }
        let p = sep.ct.period.unwrap();
        let pls = sol.layout_snapshot().placed_items().values().map(|pi| { let (x, y) = pi.d_transf().translation(); (pi.item().idx(), DTransformation::new(pi.d_transf().rotation(), (x - p.m, y))) }).collect();
        let t2 = Instant::now();
        let raw = Block { k: cur.k, w: p.w, pls };
        let o = crate::compact::Opt { goal: (cur.w * (1.0 + if home.is_none() && h.chain > 0 { temp.max(h.kick) } else { temp })) as f64, tr1: h.tr1, sym, lazy: h.lazy, ltol: h.ltol, tr0: h.tr0, rf: h.rf, base: if h.cut { cur.w as f64 } else { 0.0 }, ..Default::default() };
        let b = if clean { crate::compact::compact_with(inst, &raw, deadline, o) } else {
            let b = crate::compact::compact_with(inst, &raw, deadline, crate::compact::Opt { deep: h.deep, ..o });
            if b.pls == raw.pls && b.w == raw.w { t_cmp += t2.elapsed().as_secs_f32(); continue; } // overlaps stayed
            ok[mv] += 1; b
        };
        t_cmp += t2.elapsed().as_secs_f32();
        if h.fixed { let d = b.w / cur.w - 1.0; println!("T {mv} {l0:.4} {l1:.4} {d1:.4} {sepd:.4} 1 {:.4} {d:.6} {e1} {}", t2.elapsed().as_secs_f32(), sep.total_evals); for (c, l) in near.iter_mut().zip([-1e-5, 0.0005, 0.002]) { if d < l { *c += 1; } } continue; }
        let w = b.charged(inst);
        if w < wb - 1e-3 { up[mv] += 1; best = b.clone(); wb = w; since = 0; }
        let t = temp * rng.random::<f32>();
        if let Some((o, _)) = &home {
            if w < wc { cur = b; wc = w; }
            if wc < o.charged(inst) * (1.0 + t) { home = None; paid += 1; }
        } else if w < wc * (1.0 + t) { cur = b; wc = w; }
        else if h.chain > 0 && w < wc * (1.0 + h.kick) && !same_block(inst, &b, &cur) { kicks += 1; wc = w; home = Some((std::mem::replace(&mut cur, b), h.chain)); }
        else if rng.random_bool(h.back) { cur = best.clone(); wc = wb; }
    }
    if h.fixed { println!("FIX {done} {} {} {} {} {:.2} {t_ok:.2} {t_fail:.2} {t_cmp:.2}", ok.iter().sum::<i32>(), near[0], near[1], near[2], cpu_secs() - cpu); }
    if std::env::var("CMPLOG").is_ok() { eprintln!("HOP k{} {:.2} -> {:.2} tries {tries:?} separated {ok:?} better {up:?} secs separated {t_ok:.1} failed {t_fail:.1} compaction {t_cmp:.1} kicks {kicks} paid {paid}", init.k, init.density(inst) * 100.0, best.density(inst) * 100.0); }
    Ok(best)
}

/// The same layout up to a shift along the fabric and a half turn: the pieces sit at the same heights with the same turns
fn same_block(inst: &Inst, a: &Block, b: &Block) -> bool {
    if a.k != b.k || a.pls.len() != b.pls.len() { return false; }
    let key = |b: &Block, turn: bool| { let mut v: Vec<(usize, i32)> = b.pls.iter().map(|(i, d)| { let c = inst.items[*i].shape_cd().centroid(); let (s, k) = d.rotation().sin_cos(); let y = c.0 * s + c.1 * k + d.translation().1; (*i, ((if turn { inst.w as f32 - 0.02 - y } else { y }) * 1.0).round() as i32) }).collect(); v.sort(); v };
    let near = |x: &Vec<(usize, i32)>, y: &Vec<(usize, i32)>| { let bad = x.iter().zip(y).filter(|(p, q)| p.0 != q.0 || (p.1 - q.1).abs() > 2).count(); bad * 8 <= x.len() }; // loose pieces may differ
    let ka = key(a, false);
    let (kb, kt) = (key(b, false), key(b, true));
    if std::env::var("TWIN").is_ok() { let bad = |y: &Vec<(usize, i32)>| ka.iter().zip(y).filter(|(p, q)| p.0 != q.0 || (p.1 - q.1).abs() > 2).count(); eprintln!("TWIN k{} w {:.3} {:.3} differ {} {} of {} | {:?} | {:?}", a.k, a.w, b.w, bad(&kb), bad(&kt), ka.len(), &ka[..ka.len().min(10)], &kb[..kb.len().min(10)]); }
    near(&ka, &kb) || near(&ka, &kt)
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
    /** LIB=file: rough starts (one piece of every pair) carried over from similar files, tried first */ lib: Vec<Block>, /** ONCE=1: drop blocks found twice; 2: also leave a block size whose best block was found twice */ once: usize, /** settings of the hopping (HTEMP: tolerance for worse blocks) */ hop: Hop, inst: &'a Inst, search: &'a Inst, ks: Vec<(usize, bool)>, seed: u64, probe: f32, hop_at: Instant, end: Instant, th: usize, free: f32, /** a block with this many slices without gain makes room for the next one, then for new starts (0: never) */ tired: usize,
    st: std::sync::Mutex<ArenaState<'a>>,
}
struct Entry<'a> { run: Option<Run<'a>>, dens: f64 }
#[derive(Default)]
struct ArenaState<'a> { rungs: Vec<Vec<Entry<'a>>>, paused: Vec<(Run<'a>, usize, f32)>, blocks: Vec<Line>, starts: usize, refined: usize, gained: usize, /** lines dropped because another start had reached the same block */ same: usize, /** block sizes whose best block was found twice */ solved: Vec<usize> }
/// A block with the hopping time spent on it and the number of threads working on it now; `id` stays the same while the block is improved
struct Line { b: Block, secs: f32, busy: usize, id: usize, /** slices since the last real gain */ dry: usize }
enum Job<'a> { Explore(Run<'a>, usize, f32), Start(usize), Hop(Block, usize, u64) }

impl<'a> Arena<'a> {
    pub fn new(inst: &'a Inst, coarse: Option<&'a Inst>, ks: Vec<(usize, bool)>, seed: u64, probe: f32, hop_at: Instant, end: Instant, th: usize) -> Self {
        let lib: Vec<Block> = std::env::var("LIB").ok().and_then(|f| crate::ends::load_raw(&f).ok()).unwrap_or_default();
        let ev = |k: &str, d: f32| std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d);
        let d = Hop::usual();
        Arena { once: ev("ONCE", 0.0) as usize, hop: Hop { best_of: ev("XBEST", 1.0) as usize, kick: ev("KICK", 0.0), chain: ev("CHAIN", 0.0) as u32, twist: ev("TWIST", 0.0) as f64, big: ev("BIGMV", 0.0) as f64, log: std::env::var("TRYLOG").is_ok(), lmax: ev("LMAX", d.lmax), emax: ev("EMAX", d.emax), temp: ev("HTEMP", d.temp), pat: ev("PAT", d.pat as f32) as usize, size: (ev("SZLO", d.size.0), ev("SZHI", d.size.1)), grow: ev("HGROW", d.grow), smp: smp(d.smp), cut: on("CUT", d.cut), cap: caps(d.cap), dbl: ev("HDBL", d.dbl as f32) as f64, ..d }, inst, search: coarse.unwrap_or(inst), ks, seed, probe, hop_at, end, th, lib, free: std::env::var("FREEAT").ok().and_then(|v| v.parse().ok()).unwrap_or(2.0), tired: std::env::var("TIRED").ok().and_then(|v| v.parse().ok()).unwrap_or(0), st: Default::default() }
    }

    fn pick(&self) -> Job<'a> {
        let mut g = self.st.lock().unwrap();
        let s = &mut *g;
        let now = Instant::now();
        if now >= self.hop_at && !s.blocks.is_empty() {
            s.rungs.clear(); s.paused.clear();
            let p = (now - self.hop_at).as_secs_f32() / (self.end - self.hop_at).as_secs_f32().max(1e-3);
            let wide: f32 = std::env::var("HOPM").ok().and_then(|v| v.parse().ok()).unwrap_or(3.0); // blocks per thread at the beginning
            let m = (wide * self.th as f32 * (1.0 - 1.3 * p)).max(2.0) as usize; // blocks are kept sorted
            let tired = if self.tired == 0 || p > 0.9 { usize::MAX } else { self.tired };
            let open = s.blocks.iter().any(|l| !s.solved.contains(&l.b.k)); let solved = if open && p < 0.9 { s.solved.clone() } else { vec![] };
            if let Some(l) = s.blocks.iter_mut().filter(|l| l.dry < tired && !solved.contains(&l.b.k)).take(m).min_by(|a, b| (a.secs + 1e3 * a.busy as f32).total_cmp(&(b.secs + 1e3 * b.busy as f32))) && (tired == usize::MAX || l.busy == 0) {
                l.busy += 1; s.refined += 1;
                return Job::Hop(l.b.clone(), l.id, self.seed * 7000 + s.refined as u64);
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
                Job::Hop(b, id, sd) => {
                    let t = self.slice(b.k).min(left() - 0.7);
                    // symmetric blocks have half the variables; near the end the symmetry is given up for the last bit
                    let p = 1.0 - self.end.saturating_duration_since(Instant::now()).as_secs_f32() / (self.end - self.hop_at).as_secs_f32().max(1e-3);
                    let n = hop_with(self.inst, &b, sd, Instant::now() + secs(t), Hop { sym: p < self.free, ..self.hop });
                    let mut s = self.st.lock().unwrap();
                    if let Some(l) = s.blocks.iter_mut().find(|l| l.id == id) {
                        l.busy -= 1; l.secs += t; l.dry += 1;
                        if let Ok(n) = n && let (a, b) = (n.worth(self.inst), l.b.worth(self.inst)) && a > b + 1e-6 { if a > b + 2e-4 { l.dry = 0; } l.b = n; s.gained += 1; }
                    }
                    self.sort(&mut s);
                    continue;
                }
                Job::Start(i) => { let (mut k, sym) = self.ks[i % self.ks.len()]; if sym { let s = self.st.lock().unwrap(); while s.solved.contains(&k) { k += 2; } } let l = self.lib.get(i / 2); if let Some(b) = l { k = b.k; }
                    match if let Some(b) = l { Run::new_with(if i % 2 == 0 { self.inst } else { self.search }, k, self.seed * 1000 + i as u64, 0.0, Some(b), true, true) } else { Run::new(self.search, k, self.seed * 1000 + i as u64, 0.0, None, sym) } { Ok(mut r) => { r.id = i; (r, 0, self.probe * (r_scale(self.inst, k))) }, Err(_) => continue } }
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

    fn slice(&self, k: usize) -> f32 { 5.0 * r_scale(self.inst, k) }

    fn sort(&self, s: &mut ArenaState<'a>) {
        s.blocks.sort_by_cached_key(|x| std::cmp::Reverse((x.b.worth(self.inst) * 1e9) as i64));
        if self.once == 0 { return; }
        // two starts that ended at the same block: one line is enough
        let mut i = 1;
        while i < s.blocks.len() {
            let twin = (0..i).rev().take_while(|j| (s.blocks[*j].b.density(self.inst) - s.blocks[i].b.density(self.inst)).abs() < 1e-4).find(|j| same_block(self.inst, &s.blocks[*j].b, &s.blocks[i].b));
            if let Some(j) = twin {
                let k = s.blocks[i].b.k;
                if self.once > 1 && !s.blocks[..j].iter().any(|l| l.b.k == k) && s.blocks[i].secs + s.blocks[j].secs > 0.0 && !s.solved.contains(&k) { s.solved.push(k); }
                s.blocks.remove(i); s.same += 1;
            } else { i += 1; }
        }
    }

    /// One line per start: a later, denser block of the same start replaces the earlier one
    fn add(&self, s: &mut ArenaState<'a>, b: Block, id: usize) {
        match s.blocks.iter_mut().find(|l| l.id == id) {
            Some(l) => if b.worth(self.inst) > l.b.worth(self.inst) { l.b = b; },
            None => s.blocks.push(Line { b, secs: 0.0, busy: 0, id, dry: 0 }),
        }
        self.sort(s);
        if s.blocks.len() > 4 * self.th.max(6) { let n = 4 * self.th.max(6); s.blocks.truncate(n); }
    }

    pub fn blocks(&self) -> Vec<Block> { self.st.lock().unwrap().blocks.iter().map(|b| b.b.clone()).collect() }
    pub fn stats(&self) -> String { let s = self.st.lock().unwrap(); format!("starts {} levels {:?} hops {} gained {}{}", s.starts, s.rungs.iter().map(|r| r.len()).collect::<Vec<_>>(), s.refined, s.gained, if s.same > 0 { format!(" same {} solved {:?}", s.same, s.solved) } else { String::new() }) + &if self.lib.is_empty() { String::new() } else { format!(" lib {} best starts {:?}", self.lib.len(), s.blocks.iter().take(6).map(|l| l.id).collect::<Vec<_>>()) } }
}

/// Larger blocks need longer to show their quality
fn r_scale(inst: &Inst, k: usize) -> f32 { ((inst.pieces.iter().map(|p| p.qty).sum::<usize>() * k) as f32 / 50.0).clamp(0.5, 2.5) }
