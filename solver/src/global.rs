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
pub(crate) fn clamp(inst: &Inst, (i, dt): Pl, l: f32) -> Pl {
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
pub fn lns(inst: &Inst, sep: &mut Separator) { lns_at(inst, sep, None) }

/// `lns` centred on the piece `at`, down to that piece alone
pub fn lns_at(inst: &Inst, sep: &mut Separator, at: Option<PItemKey>) {
    let n = sep.prob.layout().placed_items().len();
    let mut v: Vec<(f32, PItemKey)>;
    let (cx, cy) = if let Some(k) = at {
        sep.prob.layout().placed_items()[k].d_transf().translation()
    } else {
        let worst = sep.prob.layout().placed_items().keys().max_by(|a, b| sep.ct.get_loss(*a).total_cmp(&sep.ct.get_loss(*b))).unwrap();
        let rnd = sep.rng.random_range(0..n);
        let pk = if sep.ct.get_loss(worst) > 0.0 && sep.rng.random_bool(0.5) { worst } else { sep.prob.layout().placed_items().keys().nth(rnd).unwrap() };
        sep.prob.layout().placed_items()[pk].d_transf().translation()
    };
    v = sep.prob.layout().placed_items().iter().filter(|(k, _)| !sep.frozen.contains(k)).map(|(k, p)| { let t = p.d_transf().translation(); ((t.0 - cx).hypot(t.1 - cy), k) }).collect();
    v.sort_by(|a, b| a.0.total_cmp(&b.0));
    let m = if at.is_some() {
        let top = (n as f32 * 0.12) as usize;
        sep.rng.random_range(1..=top.max(3))
    } else {
        ((n as f32 * sep.rng.random_range(0.04..0.15)) as usize).max(2)
    };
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

/// Centre of a large empty circle: the best of `m` random points of the block, with its radius
fn empty_spot(inst: &Inst, sep: &mut Separator, m: usize) -> Option<((f32, f32), f32)> {
    let per = sep.ct.period.unwrap();
    let polys: Vec<(Vec<(f32, f32)>, [f32; 4])> = sep.prob.layout().placed_items().values().map(|p| {
        let (s, c) = p.d_transf().rotation().sin_cos();
        let (x, y) = p.d_transf().translation();
        let v: Vec<(f32, f32)> = inst.items[p.item().idx()].shape_cd().vertices().iter().map(|q| (q.0 * c - q.1 * s + x, q.0 * s + q.1 * c + y)).collect();
        let b = v.iter().fold([f32::MAX, f32::MAX, f32::MIN, f32::MIN], |b, q| [b[0].min(q.0), b[1].min(q.1), b[2].max(q.0), b[3].max(q.1)]);
        (v, b)
    }).collect();
    let mut best: Option<((f32, f32), f32)> = None;
    'pt: for _ in 0..m {
        let (x, y) = (per.m + sep.rng.random_range(0.0..per.w), sep.rng.random_range(0.0..inst.w as f32));
        let mut r = y.min(inst.w as f32 - y);
        for (v, b) in &polys { for dx in [-per.w, 0.0, per.w] {
            let q = (x + dx, y);
            let lim = best.map_or(0.0, |b| b.1);
            if r <= lim { continue 'pt; }
            if q.0 < b[0] - r || q.0 > b[2] + r || q.1 < b[1] - r || q.1 > b[3] + r { continue; }
            let mut inside = false;
            for i in 0..v.len() {
                let (a, c) = (v[i], v[(i + 1) % v.len()]);
                if (a.1 > q.1) != (c.1 > q.1) && q.0 < (c.0 - a.0) * (q.1 - a.1) / (c.1 - a.1) + a.0 { inside = !inside; }
                let (ex, ey) = (c.0 - a.0, c.1 - a.1);
                let t = (((q.0 - a.0) * ex + (q.1 - a.1) * ey) / (ex * ex + ey * ey).max(1e-9)).clamp(0.0, 1.0);
                r = r.min((q.0 - a.0 - t * ex).hypot(q.1 - a.1 - t * ey));
            }
            if inside { continue 'pt; }
        } }
        if best.is_none_or(|b| r > b.1) { best = Some(((x, y), r)); }
    }
    best
}

/// Centroid and direction of the long axis of a piece in its own frame
fn axis(inst: &Inst, i: usize) -> ((f32, f32), f32) {
    let s = inst.items[i].shape_cd(); let c = s.centroid();
    let (mut xx, mut yy, mut xy) = (0f32, 0f32, 0f32);
    let v = s.vertices();
    for k in 0..v.len() { // second moments of the triangles between the centroid and the edges
        let (a, b) = ((v[k].0 - c.0, v[k].1 - c.1), (v[(k + 1) % v.len()].0 - c.0, v[(k + 1) % v.len()].1 - c.1));
        let d = a.0 * b.1 - a.1 * b.0;
        xx += d * (a.0 * a.0 + a.0 * b.0 + b.0 * b.0); yy += d * (a.1 * a.1 + a.1 * b.1 + b.1 * b.1);
        xy += d * (2.0 * a.0 * a.1 + a.0 * b.1 + b.0 * a.1 + 2.0 * b.0 * b.1) / 2.0;
    }
    ((c.0, c.1), 0.5 * (2.0 * xy).atan2(xx - yy))
}

/// Pose that puts the centre of piece `i` at `at`, turned to `a`
fn centred(inst: &Inst, i: usize, at: (f32, f32), a: f32, l: f32) -> DTransformation {
    let a = inst.angle(a) as f32;
    let c = inst.items[i].shape_cd().centroid(); let (s, k) = a.sin_cos();
    clamp(inst, (i, DTransformation::new(a, (at.0 - c.0 * k + c.1 * s, at.1 - c.0 * s - c.1 * k))), l).1
}

fn centre(inst: &Inst, i: usize, dt: DTransformation) -> (f32, f32) {
    let c = inst.items[i].shape_cd().centroid(); let (s, k) = dt.rotation().sin_cos(); let t = dt.translation();
    (t.0 + c.0 * k - c.1 * s, t.1 + c.0 * s + c.1 * k)
}

/// Exchange two free pieces of different types and similar size, each centred on the other one's place and turned to its long axis
pub fn exchange_free(inst: &Inst, sep: &mut Separator, first: Option<PItemKey>) {
    let l = sep.prob.strip_width();
    let v: Vec<(PItemKey, usize, DTransformation)> = sep.prob.layout().placed_items().iter().filter(|(k, _)| !sep.frozen.contains(k)).map(|(k, p)| (k, p.item().idx(), p.d_transf())).collect();
    if v.len() < 2 { return; }
    let swap = |sep: &mut Separator, a: (PItemKey, usize, DTransformation), b: (PItemKey, usize, DTransformation)| {
        let (pa, pb) = (centre(inst, a.1, a.2), centre(inst, b.1, b.2));
        let (ta, tb) = (axis(inst, a.1).1 + a.2.rotation(), axis(inst, b.1).1 + b.2.rotation());
        let half = |s: &mut Separator| if s.rng.random_bool(0.5) { std::f32::consts::PI } else { 0.0 };
        let (ra, rb) = (tb - axis(inst, a.1).1 + half(sep), ta - axis(inst, b.1).1 + half(sep));
        sep.move_item(a.0, centred(inst, a.1, pb, ra, l));
        sep.move_item(b.0, centred(inst, b.1, pa, rb, l));
    };
    if let Some(a) = first.and_then(|k| v.iter().find(|x| x.0 == k)).copied() {
        let partners: Vec<_> = v.iter().copied().filter(|b| {
            let r = inst.items[a.1].area() / inst.items[b.1].area();
            a.1 != b.1 && (0.5..2.0).contains(&r)
        }).collect();
        if !partners.is_empty() {
            let b = partners[sep.rng.random_range(0..partners.len())];
            swap(sep, a, b);
            return;
        }
        // Fallback if `first` has no area-matched partner among free pieces (e.g. unique largest piece).
    }
    for _ in 0..50 {
        let (a, b) = (v[sep.rng.random_range(0..v.len())], v[sep.rng.random_range(0..v.len())]);
        let r = inst.items[a.1].area() / inst.items[b.1].area();
        if a.1 == b.1 || !(0.5..2.0).contains(&r) { continue; }
        swap(sep, a, b);
        return;
    }
}

/// A half turn preserves the extent of the box. On the eight-angle grid,
/// also try adjacent orientations so a narrow gap can accept a diagonal.
pub fn turn_in_place(inst: &Inst, i: usize, dt: DTransformation, l: f32, rng: &mut Rng) -> DTransformation {
    use std::f32::consts::{FRAC_PI_4, PI};
    let delta = if inst.rots.len() == 8 {
        [PI, PI, FRAC_PI_4, -FRAC_PI_4][rng.random_range(0..4)]
    } else { PI };
    centred(inst, i, centre(inst, i, dt), dt.rotation() + delta, l)
}

/// Turn one or two free pieces about their centroids
pub fn flip_free(inst: &Inst, sep: &mut Separator, mut first: Option<PItemKey>) {
    let l = sep.prob.strip_width();
    for _ in 0..sep.rng.random_range(1..=2) {
        let v: Vec<(PItemKey, usize, DTransformation)> = sep.prob.layout().placed_items().iter().filter(|(k, _)| !sep.frozen.contains(k)).map(|(k, p)| (k, p.item().idx(), p.d_transf())).collect();
        if v.is_empty() { return; }
        let r = sep.rng.random_range(0..v.len());
        let (pk, idx, dt) = first.take().and_then(|k| v.iter().find(|x| x.0 == k)).copied().unwrap_or(v[r]);
        let to = turn_in_place(inst, idx, dt, l, &mut sep.rng);
        sep.move_item(pk, to);
    }
}

/// Symmetric block: two pieces of different types but similar size (and their images) exchange places
pub fn exchange_sym(inst: &Inst, sep: &mut Separator) {
    let l = sep.ct.period.unwrap().container_width();
    let v: Vec<(PItemKey, usize, DTransformation)> = sep.prob.layout().placed_items().iter().map(|(k, p)| (k, p.item().idx(), p.d_transf())).collect();
    for _ in 0..50 {
        let (a, b) = (v[sep.rng.random_range(0..v.len())], v[sep.rng.random_range(0..v.len())]);
        let r = inst.items[a.1].area() / inst.items[b.1].area();
        if a.1 == b.1 || !(0.5..2.0).contains(&r) { continue; }
        let (pa, pb) = (centre(inst, a.1, a.2), centre(inst, b.1, b.2));
        let (ta, tb) = (axis(inst, a.1).1 + a.2.rotation(), axis(inst, b.1).1 + b.2.rotation());
        let half = |s: &mut Separator| if s.rng.random_bool(0.5) { std::f32::consts::PI } else { 0.0 };
        let (ra, rb) = (tb - axis(inst, a.1).1 + half(sep), ta - axis(inst, b.1).1 + half(sep));
        sep.move_pair(a.0, centred(inst, a.1, pb, ra, l));
        sep.move_pair(b.0, centred(inst, b.1, pa, rb, l)); // of another type, so its key is still valid
        return;
    }
}

/// Symmetric block: a small piece (and its image) moves into a large empty spot
pub fn fill_sym(inst: &Inst, sep: &mut Separator) {
    let l = sep.ct.period.unwrap().container_width();
    let Some((c, _)) = empty_spot(inst, sep, 60) else { return };
    let v: Vec<(PItemKey, usize)> = sep.prob.layout().placed_items().iter().map(|(k, p)| (k, p.item().idx())).collect();
    let (k, i) = (0..3).map(|_| v[sep.rng.random_range(0..v.len())]).min_by(|a, b| inst.items[a.1].area().total_cmp(&inst.items[b.1].area())).unwrap(); // the smallest of three
    place_pair_in_gap(inst, sep, k, i, c, l);
}

/// Score every legal orientation once, stopping at the first clear fit.
fn place_pair_in_gap(inst: &Inst, sep: &mut Separator, mut k: PItemKey, i: usize, c: (f32, f32), l: f32) {
    let free = inst.rots.is_empty();
    let n = if free { 24 } else { inst.rots.len() };
    let offset = sep.rng.random_range(0..n);
    let phase = if free { sep.rng.random_range(0.0..std::f32::consts::TAU) } else { 0.0 };
    let mut best = (f32::INFINITY, None);
    for j in 0..n {
        let a = if free { phase + j as f32 * std::f32::consts::TAU / n as f32 }
                else { inst.rots[(offset + j) % n].to_radians() };
        let pose = centred(inst, i, c, a, l);
        k = sep.move_pair(k, pose);
        let loss = sep.ct.get_loss(k);
        if loss == 0.0 { return; }
        if loss < best.0 { best = (loss, Some(pose)); }
    }
    if let Some(pose) = best.1 { sep.move_pair(k, pose); }
}

/// Half of the smallest width of a piece, measured across its long axis
fn half_width(inst: &Inst, i: usize) -> f32 {
    let (c, a) = axis(inst, i); let (s, k) = a.sin_cos();
    let (lo, hi) = inst.items[i].shape_cd().vertices().iter().map(|v| (v.1 - c.1) * k - (v.0 - c.0) * s).fold((f32::MAX, f32::MIN), |(a, b), x| (a.min(x), b.max(x)));
    (hi - lo) / 2.0
}

/// Symmetric block: push the pieces around an empty spot away from it and put a piece from elsewhere there (all with their images)
pub fn dig_sym(inst: &Inst, sep: &mut Separator) {
    let per = sep.ct.period.unwrap(); let l = per.container_width();
    let m = sep.rng.random_range(6..60); // few points: often another spot than the largest
    let Some((c, r)) = empty_spot(inst, sep, m) else { return };
    let v: Vec<(usize, DTransformation, (f32, f32))> = sep.prob.layout().placed_items().values().map(|p| {
        let q = centre(inst, p.item().idx(), p.d_transf());
        (p.item().idx(), p.d_transf(), ((q.0 - c.0 + per.w / 2.0).rem_euclid(per.w) - per.w / 2.0, q.1 - c.1))
    }).collect();
    let far: Vec<usize> = (0..v.len()).filter(|&j| v[j].2.0.hypot(v[j].2.1) > 150.0).collect();
    if far.is_empty() { return; }
    let j = (0..2).map(|_| far[sep.rng.random_range(0..far.len())]).min_by(|a, b| inst.items[v[*a].0].area().total_cmp(&inst.items[v[*b].0].area())).unwrap();
    let find = |sep: &Separator, i: usize, dt: DTransformation| sep.prob.layout().placed_items().iter().filter(|(_, p)| p.item().idx() == i).map(|(k, p)| (per.pose_dist(dt, p.d_transf()), k)).min_by(|a, b| a.0.total_cmp(&b.0)).unwrap().1;
    let h = half_width(inst, v[j].0);
    let push = (h - r).max(0.0) * sep.rng.random_range(0.4..1.2);
    let reach = 3.0 * h + 200.0;
    let mut done: Vec<(usize, DTransformation)> = vec![(v[j].0, v[j].1)];
    for (i, dt, d) in v.iter().copied() {
        let e = d.0.hypot(d.1).max(1.0);
        if push < 0.5 || e > reach || done.iter().any(|(a, o)| *a == i && (per.pose_dist(*o, dt) < 0.5 || per.pose_dist(per.image(*o), dt) < 0.5)) { continue; }
        let g = push * (1.0 - e / reach) / e; let (x, y) = dt.translation();
        let k = find(sep, i, dt);
        sep.move_pair(k, clamp(inst, (i, DTransformation::new(dt.rotation(), (x + g * d.0, y + g * d.1))), l).1);
        done.push((i, dt));
    }
    let k = find(sep, v[j].0, v[j].1);
    place_pair_in_gap(inst, sep, k, v[j].0, c, l);
}

/// Reinsert a pair selected by the compaction LP. Move it away from its
/// old position first, otherwise a zero-loss incumbent always wins.
pub fn relocate_pair(inst: &Inst, sep: &mut Separator, (i, pose): Pl) {
    let per = sep.ct.period.unwrap();
    let (x, y) = pose.translation();
    let old = DTransformation::new(pose.rotation(), (x + per.m, y));
    let Some((pk, _)) = sep.prob.layout().placed_items().iter()
        .filter(|(_, p)| p.item().idx() == i)
        .min_by(|(_, a), (_, b)| per.pose_dist(old, a.d_transf()).total_cmp(&per.pose_dist(old, b.d_transf())))
    else { return };
    let target = (per.m + sep.rng.random_range(0.0..per.w), sep.rng.random_range(0.0..per.sym_h));
    let dt = centred(inst, i, target, pose.rotation(), per.container_width());
    let pk = sep.move_pair(pk, dt);
    let mut sc = sep.config.sample_config;
    sc.n_container_samples = 800;
    sc.n_focussed_samples = 0;
    if let (Some((dt, _)), _) = search_item(sep.prob.layout(), &inst.items[i], pk, &sep.ct, sc, &mut sep.rng) {
        sep.move_pair(pk, dt);
    }
}

pub fn lns_sym(inst: &Inst, sep: &mut Separator) { lns_sym_with(inst, sep, 0.04, 0.15, 0.0) }

/// LNS for a 180-degree symmetric block: pieces are moved together with their partners.
/// `lo`..`hi`: how many pairs are re-placed, as a share of all pieces
/// `hole`: how often the re-placed pieces are those around a large empty spot instead of around a random piece
pub fn lns_sym_with(inst: &Inst, sep: &mut Separator, lo: f32, hi: f32, hole: f64) {
    let per = sep.ct.period.unwrap();
    let n = sep.prob.layout().placed_items().len();
    let rnd = sep.rng.random_range(0..n);
    let worst = sep.prob.layout().placed_items().keys().max_by(|a, b| sep.ct.get_loss(*a).total_cmp(&sep.ct.get_loss(*b))).unwrap();
    // without any overlap there is no worst piece (it would always be the same one)
    let pk = if sep.ct.get_loss(worst) > 0.0 && sep.rng.random_bool(0.5) { worst } else { sep.prob.layout().placed_items().keys().nth(rnd).unwrap() };
    let mut c = sep.prob.layout().placed_items()[pk].d_transf().translation();
    if hole > 0.0 && sep.rng.random_bool(hole) { if let Some((p, _)) = empty_spot(inst, sep, 60) { c = p; } }
    let mut v: Vec<(f32, usize, DTransformation)> = sep.prob.layout().placed_items().values().map(|p| { let t = p.d_transf().translation(); ({ let d = (t.0 - c.0).rem_euclid(per.w); d.min(per.w - d).hypot(t.1 - c.1) }, p.item().idx(), p.d_transf()) }).collect();
    v.sort_by(|a, b| a.0.total_cmp(&b.0));
    let m = ((n as f32 * sep.rng.random_range(lo..hi)) as usize).max(if lo < 0.04 { 1 } else { 2 });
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
    let steps = if sparrow::sample::opt() { 128 } else { 32 };
    let mut best: (usize, Vec<Pl>) = (0, vec![]);
    for q in 0..steps {
        let mut cnt = vec![0usize; inst.pieces.len()];
        let mut out = vec![];
        for j in -1..=m { for (i, dt) in &b.pls {
            let (x, y) = dt.translation();
            let p = (*i, DTransformation::new(dt.rotation(), (x + (j as f32 - q as f32 / steps as f32) * b.w, y)));
            if (clamp(inst, p, l).1.translation().0 - p.1.translation().0).abs() < 1e-3 { cnt[*i] += 1; out.push(p); }
        } }
        let n = cnt.iter().zip(&inst.pieces).filter(|(_, p)| p.qty > 0).map(|(c, p)| c / p.qty).min().unwrap_or(0);
        if n > best.0 { best = (n, out); }
    }
    best.1
}
