//! Whole-fabric search: fixed 6000 x 1500 container, try to separate all pieces of `n` sets.
use crate::block::Block;
use crate::inst::{Inst, Pl};
use anyhow::Result;
use jagua_rs::Instant;
use jagua_rs::entities::PItemKey;
use jagua_rs::geometry::DTransformation;
use jagua_rs::probs::spp::entities::{SPPlacement, SPProblem, SPSolution};
use rand::rngs::Xoshiro256PlusPlus;
use rand::{RngExt, SeedableRng};
use sparrow::config::DEFAULT_SPARROW_CONFIG;
use sparrow::consts::LBF_SAMPLE_CONFIG;
use sparrow::optimizer::explore::disrupt_solution;
use sparrow::optimizer::lbf::LBFBuilder;
use sparrow::optimizer::separator::Separator;
use sparrow::sample::search::search_item;
use sparrow::util::listener::DummySolListener;

#[derive(Clone, Copy, PartialEq)]
pub enum Disrupt { Swap, Lns }

type Rng = Xoshiro256PlusPlus;

pub fn to_pls(s: &SPSolution) -> Vec<Pl> {
    s.layout_snapshot().placed_items().values().map(|p| (p.item().idx(), p.d_transf())).collect()
}

/// Clamp a pose so that the piece lies inside the fabric
fn clamp(inst: &Inst, (i, dt): Pl, l: f32) -> Pl {
    let (s, c) = dt.rotation().sin_cos();
    let (x, y) = dt.translation();
    let (mut a, mut b) = ((f32::MAX, f32::MIN), (f32::MAX, f32::MIN));
    for p in inst.items[i].shape_cd().vertices() {
        let (u, v) = (p.0 * c - p.1 * s, p.0 * s + p.1 * c);
        a = (a.0.min(u), a.1.max(u)); b = (b.0.min(v), b.1.max(v));
    }
    let h = crate::inst::SEP / 2.0 + 0.01;
    let f = |t: f32, e: (f32, f32), len: f32| t.max(h - e.0).min(len - h - e.1);
    (i, DTransformation::new(dt.rotation(), (f(x, a, l), f(y, b, inst.w as f32 - 0.02))))
}

/// Clamp in y only (periodic block)
pub fn clamp_y(inst: &Inst, p: Pl) -> Pl {
    let x = p.1.translation().0;
    let q = clamp(inst, (p.0, DTransformation::new(p.1.rotation(), (1e5, p.1.translation().1))), 2e5).1;
    (p.0, DTransformation::new(q.rotation(), (x, q.translation().1)))
}

fn separator(inst: &Inst, n: usize, pls: &[Pl], workers: usize, rng: &mut Rng) -> Result<Separator> {
    let mut prob = SPProblem::new(inst.sp(n, inst.inner_l()))?;
    for &(item_idx, d_transf) in pls { prob.place_item(SPPlacement { item_idx, d_transf }); }
    let mut sc = DEFAULT_SPARROW_CONFIG.expl_cfg.separator_config;
    if let Ok(v) = std::env::var("TUNEG") { let v: Vec<usize> = v.split(',').map(|x| x.parse().unwrap()).collect(); sc.iter_no_imprv_limit = v[0]; sc.strike_limit = v[1]; }
    sc.n_workers = workers; sc.log_level = log::Level::Debug;
    Ok(Separator::new(prob, Rng::seed_from_u64(rng.random()), sc))
}

/// Greedily re-position the given (already placed) pieces where they overlap least, largest first
fn reinsert(inst: &Inst, sep: &mut Separator, mut pks: Vec<PItemKey>) {
    pks.sort_by(|a, b| {
        let f = |k: PItemKey| sep.prob.layout().placed_items()[k].item().area();
        f(*b).total_cmp(&f(*a))
    });
    for pk in pks {
        let item = inst.items[sep.prob.layout().placed_items()[pk].item().idx()].clone();
        let mut sc = sep.config.sample_config; sc.n_container_samples = 400; sc.n_focussed_samples = 0;
        let mut r = Rng::seed_from_u64(sep.rng.random());
        if let (Some((dt, _)), _) = search_item(sep.prob.layout(), &item, pk, &sep.ct, sc, &mut r) { sep.move_item(pk, dt); }
    }
}

/// LNS destroy-repair: take 8-20 % of the pieces around a random point (or the worst collisions) and re-insert them
pub fn lns(inst: &Inst, sep: &mut Separator) {
    let n = sep.prob.layout().placed_items().len();
    let mut v: Vec<(f32, PItemKey)>;
    let (cx, cy) = {
        let worst = sep.prob.layout().placed_items().keys().max_by(|a, b| sep.ct.get_loss(*a).total_cmp(&sep.ct.get_loss(*b))).unwrap();
        let rnd = sep.rng.random_range(0..n);
        let pk = if sep.rng.random_bool(0.5) { worst } else { sep.prob.layout().placed_items().keys().nth(rnd).unwrap() };
        sep.prob.layout().placed_items()[pk].d_transf().translation()
    };
    v = sep.prob.layout().placed_items().iter().filter(|(k, _)| !sep.frozen.contains(k)).map(|(k, p)| { let t = p.d_transf().translation(); ((t.0 - cx).hypot(t.1 - cy), k) }).collect();
    v.sort_by(|a, b| a.0.total_cmp(&b.0));
    let m = ((n as f32 * sep.rng.random_range(0.04..0.15)) as usize).max(2);
    let l = if sep.ct.period.is_some() { inst.inner_l() } else { sep.prob.strip_width() };
    let mut pks = vec![];
    for (_, k) in v.into_iter().take(m) {
        let idx = sep.prob.layout().placed_items()[k].item().idx();
        // random pose, snapped to the piece's allowed rotations
        let dt = sparrow::sample::uniform_sampler::convert_sample_to_closest_feasible(DTransformation::new(sep.rng.random_range(0.0..6.28), (sep.rng.random_range(0.0..l), sep.rng.random_range(0.0..inst.w as f32))), &inst.items[idx]);
        pks.push(sep.move_item(k, clamp(inst, (idx, dt), l).1));
    }
    reinsert(inst, sep, pks);
}

/// LNS for a 180-degree symmetric block: pieces are moved together with their partners
pub fn lns_sym(inst: &Inst, sep: &mut Separator) {
    let per = sep.ct.period.unwrap();
    let n = sep.prob.layout().placed_items().len();
    let rnd = sep.rng.random_range(0..n);
    let worst = sep.prob.layout().placed_items().keys().max_by(|a, b| sep.ct.get_loss(*a).total_cmp(&sep.ct.get_loss(*b))).unwrap();
    let pk = if sep.rng.random_bool(0.5) { worst } else { sep.prob.layout().placed_items().keys().nth(rnd).unwrap() };
    let c = sep.prob.layout().placed_items()[pk].d_transf().translation();
    let mut v: Vec<(f32, usize, DTransformation)> = sep.prob.layout().placed_items().values().map(|p| { let t = p.d_transf().translation(); ((t.0 - c.0).hypot(t.1 - c.1), p.item().idx(), p.d_transf()) }).collect();
    v.sort_by(|a, b| a.0.total_cmp(&b.0));
    let m = ((n as f32 * sep.rng.random_range(0.04..0.15)) as usize).max(2);
    let mut take: Vec<(usize, DTransformation)> = vec![];
    for (_, i, dt) in v { // one representative per symmetric pair
        if take.len() >= m { break; }
        if !take.iter().any(|(j, o)| *j == i && per.pose_dist(per.image(*o), dt) < 0.5) { take.push((i, dt)); }
    }
    let find = |sep: &Separator, i: usize, dt: DTransformation| sep.prob.layout().placed_items().iter().filter(|(_, p)| p.item().idx() == i).map(|(k, p)| (per.pose_dist(dt, p.d_transf()), k)).min_by(|a, b| a.0.total_cmp(&b.0)).unwrap().1;
    for t in take.iter_mut() {
        let k = find(sep, t.0, t.1);
        let dt = sparrow::sample::uniform_sampler::convert_sample_to_closest_feasible(DTransformation::new(sep.rng.random_range(0.0..6.28), (per.m + sep.rng.random_range(0.0..per.w), sep.rng.random_range(0.0..inst.w as f32))), &inst.items[t.0]);
        let k = sep.move_pair(k, clamp(inst, (t.0, dt), per.container_width()).1);
        t.1 = sep.prob.layout().placed_items()[k].d_transf();
    }
    take.sort_by(|a, b| inst.items[b.0].area().total_cmp(&inst.items[a.0].area()));
    for (i, dt) in take {
        let k = find(sep, i, dt);
        let item = inst.items[i].clone();
        let mut sc = sep.config.sample_config; sc.n_container_samples = 400; sc.n_focussed_samples = 0;
        let mut r = Rng::seed_from_u64(sep.rng.random());
        if let (Some((dt, _)), _) = search_item(sep.prob.layout(), &item, k, &sep.ct, sc, &mut r) { sep.move_pair(k, dt); }
    }
}

/// N+1 with one independent search per thread, each from its own block and its own cut; the first success stops the others
pub fn attempt_par(inst: &Inst, n: usize, starts: &[(Vec<Pl>, Vec<Pl>)], seed: u64, deadline: Instant) -> Option<Vec<Pl>> {
    let hit = std::sync::atomic::AtomicBool::new(false);
    crate::par(starts.len(), |i| {
        let r = attempt_hit(inst, n, &starts[i].0, &starts[i].1, 1, seed + 911 * i as u64, deadline, if i % 2 == 0 { Disrupt::Lns } else { Disrupt::Swap }, Some(&hit), None).ok().flatten();
        if r.is_some() { hit.store(true, std::sync::atomic::Ordering::Relaxed); }
        r
    }).into_iter().flatten().next()
}

/// Separate a (possibly overlapping) layout of `n` sets inside the fabric; keep disrupting until `deadline`.
pub fn attempt(inst: &Inst, n: usize, pls: &[Pl], fresh: &[Pl], workers: usize, seed: u64, deadline: Instant, dis: Disrupt) -> Result<Option<Vec<Pl>>> {
    if !std::env::args().any(|a| a == "--lpsep") { return attempt_hit(inst, n, pls, fresh, workers, seed, deadline, dis, None, None); }
    // one extra thread tries to finish the least overlapping layouts with a joint LP move
    use std::sync::{Mutex, atomic::{AtomicBool, Ordering::Relaxed}};
    let (hit, over, best) = (AtomicBool::new(false), AtomicBool::new(false), Mutex::new(None::<(f32, Vec<Pl>)>));
    std::thread::scope(|s| {
        let h = s.spawn(|| {
            while !over.load(Relaxed) && Instant::now() < deadline {
                let Some((_, p)) = best.lock().unwrap().take() else { std::thread::sleep(std::time::Duration::from_millis(20)); continue };
                let r = crate::compact::resolve(inst, &p, &|| over.load(Relaxed) || Instant::now() >= deadline);
                if r.is_some() { hit.store(true, Relaxed); return r; }
            }
            None
        });
        let r = attempt_hit(inst, n, pls, fresh, workers, seed, deadline, dis, Some(&hit), Some(&best));
        over.store(true, Relaxed);
        let l = h.join().unwrap();
        Ok(r?.or(l))
    })
}
fn attempt_hit(inst: &Inst, n: usize, pls: &[Pl], fresh: &[Pl], workers: usize, seed: u64, deadline: Instant, dis: Disrupt, hit: Option<&std::sync::atomic::AtomicBool>, share: Option<&std::sync::Mutex<Option<(f32, Vec<Pl>)>>>) -> Result<Option<Vec<Pl>>> {
    let mut rng = Rng::seed_from_u64(seed);
    let mut sep = separator(inst, n, &[pls, fresh].concat(), workers, &mut rng)?;
    if !fresh.is_empty() {
        let pks: Vec<_> = sep.prob.layout().placed_items().keys().skip(pls.len()).collect();
        reinsert(inst, &mut sep, pks);
    }
    struct Term<'a>(Instant, Option<&'a std::sync::atomic::AtomicBool>);
    impl sparrow::util::terminator::Terminator for Term<'_> {
        fn kill(&self) -> bool { Instant::now() > self.0 || self.1.is_some_and(|h| h.load(std::sync::atomic::Ordering::Relaxed)) }
        fn new_timeout(&mut self, _: std::time::Duration) {}
        fn timeout_at(&self) -> Option<Instant> { Some(self.0) }
    }
    let term = Term(deadline, hit);
    let mut pool: Vec<(SPSolution, f32)> = vec![];
    while Instant::now() < deadline && !hit.is_some_and(|h| h.load(std::sync::atomic::Ordering::Relaxed)) {
        let (sol, ct) = sep.separate(&term, &mut DummySolListener);
        let loss = ct.get_total_loss();
        if loss == 0.0 { return Ok(Some(to_pls(&sol))); }
        if let Some(m) = share { let mut g = m.lock().unwrap(); if g.as_ref().is_none_or(|x| loss < x.0) { *g = Some((loss, to_pls(&sol))); } }
        let at = pool.partition_point(|(_, o)| *o < loss);
        pool.insert(at, (sol, loss));
        let r: f32 = rng.random::<f32>() * rng.random::<f32>();
        let pick = pool[(r * pool.len() as f32) as usize].0.clone();
        sep.rollback(&pick, None);
        match dis { Disrupt::Swap => disrupt_solution(&mut sep, &DEFAULT_SPARROW_CONFIG.expl_cfg), Disrupt::Lns => lns(inst, &mut sep) }
    }
    Ok(None)
}

/// Random overlapping poses for one extra set
pub fn extra_set(inst: &Inst, seed: u64) -> Vec<Pl> {
    let mut rng = Rng::seed_from_u64(seed);
    let l = inst.inner_l();
    inst.pieces.iter().enumerate().flat_map(|(i, p)| std::iter::repeat_n(i, p.qty)).map(|i|
        clamp(inst, (i, sparrow::sample::uniform_sampler::convert_sample_to_closest_feasible(DTransformation::new(rng.random_range(0.0..6.28), (rng.random_range(0.0..l), rng.random_range(0.0..inst.w as f32))), &inst.items[i])), l)).collect()
}

/// Stock LBF construction of `n` sets: layout and the strip length it needs
pub fn lbf(inst: &Inst, n: usize, seed: u64) -> Result<(Vec<Pl>, f32)> {
    let p = LBFBuilder::new(inst.sp(n, inst.inner_l()), Rng::seed_from_u64(seed), LBF_SAMPLE_CONFIG)?.construct()?.prob;
    Ok((to_pls(&p.save()), p.strip_width()))
}

/// Largest n for which plain LBF fits in the fabric
pub fn lbf_max(inst: &Inst, seed: u64) -> Result<(usize, Vec<Pl>)> {
    let ub = (inst.l * inst.w / inst.set_area) as usize;
    let mut n = ((ub as f64 * 0.72) as usize).max(1);
    let mut best = (0, vec![]);
    loop {
        let (p, w) = lbf(inst, n, seed)?;
        if w <= inst.inner_l() { best = (n, p); n += 1; } else if best.0 > 0 || n == 1 { return Ok(best); } else { n -= 1; }
    }
}

/// Tile periodic blocks (block, copies) into a starting layout for the fabric
pub fn tile(inst: &Inst, seq: &[(&Block, usize)]) -> Vec<Pl> {
    let l = inst.inner_l();
    let nat: f32 = seq.iter().map(|(b, m)| b.w * *m as f32).sum();
    let ext = |p: &Pl| { // x-extent relative to the centre
        let (s, c) = p.1.rotation().sin_cos();
        inst.items[p.0].shape_cd().vertices().iter().map(|v| v.0 * c - v.1 * s).fold((f32::MAX, f32::MIN), |(a, b), x| (a.min(x), b.max(x)))
    };
    let mut best = (f32::MAX, vec![]);
    for q in 0..64 {
        let mut out: Vec<Pl> = vec![];
        let mut x0 = 0.0;
        for (b, m) in seq {
            let cut = b.w * q as f32 / 64.0;
            for j in 0..*m {
                for (i, dt) in &b.pls {
                    let (x, y) = dt.translation();
                    out.push((*i, DTransformation::new(dt.rotation(), (x0 + j as f32 * b.w + (x - cut).rem_euclid(b.w), y))));
                }
            }
            x0 += b.w * *m as f32;
        }
        let f = (l / nat).min(1.0);
        let off = (l - nat * f) / 2.0;
        let mut cost = 0.0;
        for p in out.iter_mut() {
            let (x, y) = p.1.translation();
            p.1 = DTransformation::new(p.1.rotation(), (x * f + off, y));
            let e = ext(p);
            let x = x * f + off;
            let o = (-(x + e.0)).max(x + e.1 - l).max(0.0);
            cost += o * (inst.items[p.0].area()).sqrt();
        }
        if cost < best.0 { best = (cost, out); }
    }
    best.1.into_iter().map(|p| clamp(inst, p, l)).collect()
}


/// Copies of one block laid side by side exactly as on the cylinder (no overlap by construction); pieces crossing the fabric ends are left out
pub fn tile_exact(inst: &Inst, b: &Block) -> Vec<Pl> {
    let l = inst.inner_l();
    let m = (l / b.w).ceil() as i32 + 1;
    let mut best: (usize, Vec<Pl>) = (0, vec![]);
    for q in 0..32 {
        let mut cnt = vec![0usize; inst.pieces.len()];
        let mut out = vec![];
        for j in -1..=m { for (i, dt) in &b.pls {
            let (x, y) = dt.translation();
            let p = (*i, DTransformation::new(dt.rotation(), (x + (j as f32 - q as f32 / 32.0) * b.w, y)));
            if (clamp(inst, p, l).1.translation().0 - p.1.translation().0).abs() < 1e-3 { cnt[*i] += 1; out.push(p); }
        } }
        let n = cnt.iter().zip(&inst.pieces).filter(|(_, p)| p.qty > 0).map(|(c, p)| c / p.qty).min().unwrap_or(0);
        if n > best.0 { best = (n, out); }
    }
    best.1
}
