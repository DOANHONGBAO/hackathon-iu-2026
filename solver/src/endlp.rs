//! Simultaneous compaction of a periodic block: all pieces and the period move together (after Li & Milenkovic 1995, extended with
//! rotation). Sequential LP; every pair of nearby convex parts keeps a separating line whose angle and offset are variables too.
#![allow(dead_code)]
use crate::block::Block;
use crate::inst::{Inst, SEP};
use clarabel::algebra::CscMatrix;
use clarabel::solver::{DefaultSettings, DefaultSolver, IPSolver, SolverStatus, SupportedConeT::NonnegativeConeT};
use jagua_rs::Instant;
use jagua_rs::geometry::DTransformation;

type P2 = [f64; 2];
/// The collision shapes already contain the required gap; this only absorbs f32 rounding
const GAP: f64 = 0.01;

fn cross(o: P2, a: P2, b: P2) -> f64 { (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]) }
fn dot(a: P2, b: P2) -> f64 { a[0] * b[0] + a[1] * b[1] }

/// Convex parts of a simple polygon: ear clipping, then greedy removal of unnecessary diagonals
fn convex_parts(v: &[P2]) -> Vec<Vec<P2>> {
    let area: f64 = (0..v.len()).map(|i| { let (a, b) = (v[i], v[(i + 1) % v.len()]); a[0] * b[1] - b[0] * a[1] }).sum();
    let mut idx: Vec<usize> = if area > 0.0 { (0..v.len()).collect() } else { (0..v.len()).rev().collect() };
    let mut parts: Vec<Vec<usize>> = vec![];
    while idx.len() > 3 {
        let n = idx.len();
        let ear = (0..n).filter(|&i| {
            let (a, b, c) = (idx[(i + n - 1) % n], idx[i], idx[(i + 1) % n]);
            cross(v[a], v[b], v[c]) > 0.0 && idx.iter().all(|&p| p == a || p == b || p == c || !(cross(v[a], v[b], v[p]) >= 0.0 && cross(v[b], v[c], v[p]) >= 0.0 && cross(v[c], v[a], v[p]) >= 0.0))
        }).max_by(|&i, &j| { // prefer fat ears
            let q = |i: usize| { let (a, b, c) = (v[idx[(i + n - 1) % n]], v[idx[i]], v[idx[(i + 1) % n]]); cross(a, b, c) / (a[0] - c[0]).hypot(a[1] - c[1]).powi(2).max(1e-9) };
            q(i).total_cmp(&q(j))
        });
        let i = ear.unwrap_or_else(|| (0..n).min_by(|&i, &j| { let q = |i: usize| cross(v[idx[(i + n - 1) % n]], v[idx[i]], v[idx[(i + 1) % n]]).abs(); q(i).total_cmp(&q(j)) }).unwrap());
        parts.push(vec![idx[(i + n - 1) % n], idx[i], idx[(i + 1) % n]]);
        idx.remove(i);
    }
    parts.push(idx);
    'merge: loop {
        for a in 0..parts.len() { for b in 0..parts.len() { if a != b {
            let (p, q) = (&parts[a], &parts[b]);
            for i in 0..p.len() {
                let (s, t) = (p[i], p[(i + 1) % p.len()]);
                let Some(j) = (0..q.len()).find(|&j| q[j] == t && q[(j + 1) % q.len()] == s) else { continue };
                let mut m: Vec<usize> = (0..p.len()).map(|x| p[(i + 1 + x) % p.len()]).collect(); // t ... s
                m.extend((2..q.len()).map(|x| q[(j + x) % q.len()]));                              // after s ... before t
                let k = m.len();
                if (0..k).all(|x| cross(v[m[x]], v[m[(x + 1) % k]], v[m[(x + 2) % k]]) >= -1e-9) {
                    parts[a] = m; parts.remove(b); continue 'merge;
                }
            }
        } } }
        break;
    }
    parts.into_iter().map(|p| p.into_iter().map(|i| v[i]).collect()).collect()
}

fn convex_hull(v: &[P2]) -> Vec<P2> {
    let mut p = v.to_vec();
    p.sort_by(|a, b| a[0].total_cmp(&b[0]).then(a[1].total_cmp(&b[1])));
    let half = |it: &mut dyn Iterator<Item = &P2>| { let mut h: Vec<P2> = vec![]; for &q in it { while h.len() > 1 && cross(h[h.len() - 2], h[h.len() - 1], q) <= 1e-9 { h.pop(); } h.push(q); } h.pop(); h };
    let mut a = half(&mut p.iter()); a.extend(half(&mut p.iter().rev())); a
}

/// Distance of two convex polygons (negative: penetration), unit normal from a to b and a point between them
fn sep(a: &[P2], b: &[P2]) -> (f64, P2, P2) {
    let mut best = (f64::MIN, [1.0, 0.0], [0.0, 0.0]);
    for (x, y, sg) in [(a, b, 1.0), (b, a, -1.0)] {
        for i in 0..x.len() {
            let (p, q) = (x[i], x[(i + 1) % x.len()]);
            let l = (q[0] - p[0]).hypot(q[1] - p[1]);
            if l < 1e-9 { continue; }
            let n = [(q[1] - p[1]) / l, -(q[0] - p[0]) / l];
            let (g, c) = y.iter().map(|&w| (dot([w[0] - p[0], w[1] - p[1]], n), w)).min_by(|s, t| s.0.total_cmp(&t.0)).unwrap();
            if g > best.0 { best = (g, [n[0] * sg, n[1] * sg], c); }
        }
    }
    if best.0 <= 0.0 { return best; }
    let mut d = (f64::MAX, [0.0; 2], [0.0; 2]);
    for (x, y, sg) in [(a, b, 1.0), (b, a, -1.0)] { // vertex of x against edge of y
        for &p in x { for i in 0..y.len() {
            let (s, t) = (y[i], y[(i + 1) % y.len()]);
            let e = [t[0] - s[0], t[1] - s[1]];
            let u = (dot([p[0] - s[0], p[1] - s[1]], e) / dot(e, e).max(1e-18)).clamp(0.0, 1.0);
            let c = [s[0] + u * e[0], s[1] + u * e[1]];
            let r = [c[0] - p[0], c[1] - p[1]];
            let l = r[0].hypot(r[1]);
            if l < d.0 { d = (l, [r[0] / l.max(1e-12) * sg, r[1] / l.max(1e-12) * sg], [(p[0] + c[0]) / 2.0, (p[1] + c[1]) / 2.0]); }
        } }
    }
    if d.0 < 1e-6 { best } else { d }
}

fn apart() -> f64 { std::env::var("APART").ok().and_then(|v| v.parse().ok()).unwrap_or(1.5) }
fn rmul() -> f64 { std::env::var("RMUL").ok().and_then(|v| v.parse().ok()).unwrap_or(1.5) }
fn ltol() -> f64 { std::env::var("LTOL").ok().and_then(|v| v.parse().ok()).unwrap_or(1e-5) }

struct Shape { /** convex hull */ conv: Vec<P2>, hull: Vec<P2>, parts: Vec<Vec<P2>>, r: f64 }
#[derive(Clone)]
struct State { c: Vec<P2>, th: Vec<f64>, w: f64, /** walls of the finite fabric */ x: (f64, f64) }
struct Pair { i: usize, j: usize, k: f64, a: Vec<P2>, b: Vec<P2>, d: f64, n: P2, o: P2 }

#[derive(Default)]
struct RotPiece {
    th: f64,
    conv: Option<crate::lp2::PartData>,
    parts: Vec<crate::lp2::PartData>,
    hull_bb: [f64; 4],
    bb: [f64; 4],
}

/// `len`: Some(x limits) for the finite fabric, None for a periodic block
struct Ctx<'a> { inst: &'a Inst, id: Vec<usize>, sh: Vec<Shape>, rot: std::cell::RefCell<Vec<RotPiece>>, lo: f64, hi: f64, /** finite fabric */ len: bool, /** the left / right wall may move */ walls: (bool, bool), /** the first `froz` pieces stay where they are */ froz: usize, /** one line for pieces whose convex hulls are apart by more than this */ apart: f64 }

fn pose(v: &[P2], c: P2, th: f64) -> Vec<P2> { let (s, k) = th.sin_cos(); v.iter().map(|p| [p[0] * k - p[1] * s + c[0], p[0] * s + p[1] * k + c[1]]).collect() }
fn bbox(v: &[P2]) -> [f64; 4] { v.iter().fold([f64::MAX, f64::MAX, f64::MIN, f64::MIN], |b, p| [b[0].min(p[0]), b[1].min(p[1]), b[2].max(p[0]), b[3].max(p[1])]) }
fn far(a: &[f64; 4], b: &[f64; 4], dx: f64, r: f64) -> bool { a[0] > b[2] + dx + r || b[0] + dx > a[2] + r || a[1] > b[3] + r || b[1] > a[3] + r }

impl Ctx<'_> {
    fn pairs(&self, s: &State, reach: f64) -> Vec<Pair> {
        let n = self.id.len();
        let q: Vec<Vec<(Vec<P2>, [f64; 4])>> = (0..n).map(|i| self.sh[self.id[i]].parts.iter().map(|p| { let v = pose(p, s.c[i], s.th[i]); let b = bbox(&v); (v, b) }).collect()).collect();
        let bb: Vec<[f64; 4]> = q.iter().map(|p| p.iter().fold([f64::MAX, f64::MAX, f64::MIN, f64::MIN], |b, (_, x)| [b[0].min(x[0]), b[1].min(x[1]), b[2].max(x[2]), b[3].max(x[3])])).collect();
        let mut out = vec![];
        for i in 0..n { for j in i..n {
            let k0 = ((bb[i][0] - reach - bb[j][2]) / s.w).ceil() as i64;
            let k1 = ((bb[i][2] + reach - bb[j][0]) / s.w).floor() as i64;
            let (k0, k1) = if self.len { if i == j || j < self.froz { continue } else { (0, 0) } } else { (k0, k1) };
            for k in k0..=k1 {
                if i == j && k <= 0 { continue; }
                let dx = k as f64 * s.w;
                if far(&bb[i], &bb[j], dx, reach) { continue; }
                if self.apart < f64::MAX {
                    let a = pose(&self.sh[self.id[i]].conv, s.c[i], s.th[i]);
                    let b = pose(&self.sh[self.id[j]].conv, [s.c[j][0] + dx, s.c[j][1]], s.th[j]);
                    let (d, nn, o) = sep(&a, &b);
                    if d > reach { continue; }
                    if d > self.apart { out.push(Pair { i, j, k: k as f64, a, b, d, n: nn, o }); continue; }
                }
                for (a, ba) in &q[i] { for (b, bx) in &q[j] {
                    if far(ba, bx, dx, reach) { continue; }
                    let b: Vec<P2> = b.iter().map(|p| [p[0] + dx, p[1]]).collect();
                    let (d, nn, o) = sep(a, &b);
                    if d <= reach { out.push(Pair { i, j, k: k as f64, a: a.clone(), b, d, n: nn, o }); }
                } }
            }
        } }
        out
    }
    fn with_rot<R>(&self, s: &State, f: impl FnOnce(&[RotPiece]) -> R) -> R {
        let mut rps = self.rot.borrow_mut();
        let n = self.id.len();
        if rps.len() != n {
            rps.clear();
            rps.resize_with(n, || RotPiece { th: f64::NAN, ..Default::default() });
        }
        for i in 0..n {
            let rp = &mut rps[i];
            let th = s.th[i];
            if rp.th != th {
                let sh = &self.sh[self.id[i]];
                if rp.parts.len() == sh.parts.len() {
                    for (pd, verts) in rp.parts.iter_mut().zip(&sh.parts) { pd.set_rot(verts, th); }
                } else {
                    rp.parts = sh.parts.iter().map(|v| crate::lp2::PartData::from_rot(v, th)).collect();
                }
                match &mut rp.conv {
                    Some(cv) => cv.set_rot(&sh.conv, th),
                    None => rp.conv = Some(crate::lp2::PartData::from_rot(&sh.conv, th)),
                }
                let mut bb = [f64::MAX, f64::MAX, f64::MIN, f64::MIN];
                for pd in &rp.parts {
                    bb[0] = bb[0].min(pd.bb[0]); bb[1] = bb[1].min(pd.bb[1]);
                    bb[2] = bb[2].max(pd.bb[2]); bb[3] = bb[3].max(pd.bb[3]);
                }
                rp.bb = bb;
                let (sn, cs) = th.sin_cos();
                let mut hbb = [f64::MAX, f64::MAX, f64::MIN, f64::MIN];
                for p in &sh.hull {
                    let x = p[0] * cs - p[1] * sn;
                    let y = p[0] * sn + p[1] * cs;
                    hbb[0] = hbb[0].min(x); hbb[1] = hbb[1].min(y);
                    hbb[2] = hbb[2].max(x); hbb[3] = hbb[3].max(y);
                }
                rp.hull_bb = hbb;
                rp.th = th;
            }
        }
        f(&rps)
    }

    fn viol(&self, s: &State) -> f64 {
        if sparrow::sample::opt() {
            return self.viol_fast(s);
        }
        let p = self.pairs(s, 0.5).iter().map(|p| GAP - p.d).fold(0.0, f64::max);
        (self.froz..self.id.len()).map(|i| { let b = bbox(&pose(&self.sh[self.id[i]].hull, s.c[i], s.th[i])); (self.lo - b[1]).max(b[3] - self.hi).max(if self.len { (s.x.0 - b[0]).max(b[2] - s.x.1) } else { f64::MIN }) }).fold(p, f64::max)
    }

    fn viol_fast(&self, s: &State) -> f64 {
        self.with_rot(s, |rps| {
            let n = self.id.len();
            let mut max_v = 0.0f64;
            for i in self.froz..n {
                let ci = s.c[i];
                let hb = rps[i].hull_bb;
                let b = [hb[0] + ci[0], hb[1] + ci[1], hb[2] + ci[0], hb[3] + ci[1]];
                let mut v = (self.lo - b[1]).max(b[3] - self.hi);
                if self.len { v = v.max(s.x.0 - b[0]).max(b[2] - s.x.1); }
                if v > max_v { max_v = v; }
            }
            for i in 0..n {
                let ci = s.c[i];
                let bi = [rps[i].bb[0] + ci[0], rps[i].bb[1] + ci[1], rps[i].bb[2] + ci[0], rps[i].bb[3] + ci[1]];
                for j in i..n {
                    let (k0, k1) = if self.len {
                        if i == j || j < self.froz { continue } else { (0, 0) }
                    } else {
                        let cj = s.c[j];
                        (((bi[0] - GAP - (rps[j].bb[2] + cj[0])) / s.w).ceil() as i64, ((bi[2] + GAP - (rps[j].bb[0] + cj[0])) / s.w).floor() as i64)
                    };
                    let cj = s.c[j];
                    let bj = [rps[j].bb[0] + cj[0], rps[j].bb[1] + cj[1], rps[j].bb[2] + cj[0], rps[j].bb[3] + cj[1]];
                    if bi[1] > bj[3] + GAP || bj[1] > bi[3] + GAP { continue; }
                    for k in k0..=k1 {
                        if i == j && k <= 0 { continue; }
                        let dx = k as f64 * s.w;
                        if bi[0] > bj[2] + dx + GAP || bj[0] + dx > bi[2] + GAP { continue; }
                        let pb = [cj[0] + dx, cj[1]];
                        if let (Some(ca), Some(cb)) = (&rps[i].conv, &rps[j].conv) {
                            if crate::lp2::sep_sat_far(ca, ci, cb, pb, GAP) { continue; }
                        }
                        for pa_part in &rps[i].parts {
                            let ba0 = pa_part.bb[0] + ci[0];
                            let ba1 = pa_part.bb[1] + ci[1];
                            let ba2 = pa_part.bb[2] + ci[0];
                            let ba3 = pa_part.bb[3] + ci[1];
                            for pb_part in &rps[j].parts {
                                if ba1 > pb_part.bb[3] + pb[1] + GAP || pb_part.bb[1] + pb[1] > ba3 + GAP
                                    || ba0 > pb_part.bb[2] + pb[0] + GAP || pb_part.bb[0] + pb[0] > ba2 + GAP { continue; }
                                let lim = GAP - max_v;
                                if let Some(d) = crate::lp2::sep_part_dist_lt(pa_part, ci, pb_part, pb, lim) {
                                    let viol = GAP - d;
                                    if viol > max_v { max_v = viol; }
                                }
                            }
                        }
                    }
                }
            }
            max_v
        })
    }

    /// One LP step inside a trust region of `tr` mm
    fn step(&self, s: &State, tr: f64, shrink: bool) -> Option<State> {
        self.step_with(s, tr, shrink, None)
    }

    fn step_with(&self, s: &State, tr: f64, shrink: bool, pressure: Option<&mut [f64]>) -> Option<State> {
        let t0 = Instant::now();
        let n = self.id.len();
        let reach = if self.apart < f64::MAX { rmul() } else { 4.0 } * tr + 1.0;
        let free = self.inst.rots.is_empty();
        // one moving wall: the purpose-built solver, over the free pieces only (its single length variable is the wall that moves)
        let own = self.len && self.walls.0 != self.walls.1 && std::env::var("CLARABEL").is_err();
        let use_opt = pressure.is_some() || sparrow::sample::opt();
        if !free && own && use_opt {
            use crate::lp2::{Lp2, Row2, NONE};
            let froz = self.froz;
            let nf = n - froz;
            let left = self.walls.0;
            let mut rows: Vec<Row2> = Vec::with_capacity(8 * nf + 128);
            self.with_rot(s, |rps| {
                for i in 0..n {
                    let ci = s.c[i];
                    let bi = [rps[i].bb[0] + ci[0], rps[i].bb[1] + ci[1], rps[i].bb[2] + ci[0], rps[i].bb[3] + ci[1]];
                    for j in (i + 1).max(froz)..n {
                        let cj = s.c[j];
                        let bj = [rps[j].bb[0] + cj[0], rps[j].bb[1] + cj[1], rps[j].bb[2] + cj[0], rps[j].bb[3] + cj[1]];
                        if bi[0] > bj[2] + reach || bj[0] > bi[2] + reach || bi[1] > bj[3] + reach || bj[1] > bi[3] + reach { continue; }
                        if self.apart < f64::MAX {
                            if let (Some(ca), Some(cb)) = (&rps[i].conv, &rps[j].conv) {
                                let Some((d, m, _o)) = crate::lp2::sep_part_shifted(ca, ci, cb, cj, reach) else { continue };
                                if d > self.apart {
                                    let gap_n = crate::lp2::support_gap(ca, ci, cb, cj, m);
                                    let mut r = Row2::empty(0.0, -1.0, gap_n - GAP);
                                    if i >= froz { r.add_piece((i - froz) as u32, m[0], m[1]); }
                                    if j >= froz { r.add_piece((j - froz) as u32, -m[0], -m[1]); }
                                    if r.i != NONE { rows.push(r); }
                                    continue;
                                }
                            }
                        }
                        for pa_part in &rps[i].parts {
                            let ba0 = pa_part.bb[0] + ci[0];
                            let ba1 = pa_part.bb[1] + ci[1];
                            let ba2 = pa_part.bb[2] + ci[0];
                            let ba3 = pa_part.bb[3] + ci[1];
                            for pb_part in &rps[j].parts {
                                if ba1 > pb_part.bb[3] + cj[1] + reach || pb_part.bb[1] + cj[1] > ba3 + reach
                                    || ba0 > pb_part.bb[2] + cj[0] + reach || pb_part.bb[0] + cj[0] > ba2 + reach { continue; }
                                let Some((_d, m, _o)) = crate::lp2::sep_part_shifted(pa_part, ci, pb_part, cj, reach) else { continue };
                                let gap_n = crate::lp2::support_gap(pa_part, ci, pb_part, cj, m);
                                let mut r = Row2::empty(0.0, -1.0, gap_n - GAP);
                                if i >= froz { r.add_piece((i - froz) as u32, m[0], m[1]); }
                                if j >= froz { r.add_piece((j - froz) as u32, -m[0], -m[1]); }
                                if r.i != NONE { rows.push(r); }
                            }
                        }
                    }
                }
                for i in froz..n {
                    let rep = (i - froz) as u32;
                    let ci = s.c[i];
                    let hb = rps[i].hull_bb;
                    let bounds = [hb[0] + ci[0], hb[1] + ci[1], hb[2] + ci[0], hb[3] + ci[1]];
                    let mut r = Row2::empty(if left { 1.0 } else { 0.0 }, -1.0, bounds[0] - s.x.0);
                    r.add_piece(rep, -1.0, 0.0); rows.push(r);
                    let mut r = Row2::empty(if left { 0.0 } else { -1.0 }, -1.0, s.x.1 - bounds[2]);
                    r.add_piece(rep, 1.0, 0.0); rows.push(r);
                    let mut r = Row2::empty(0.0, -1.0, bounds[1] - self.lo);
                    r.add_piece(rep, 0.0, -1.0); rows.push(r);
                    let mut r = Row2::empty(0.0, -1.0, self.hi - bounds[3]);
                    r.add_piece(rep, 0.0, 1.0); rows.push(r);
                    let mut r = Row2::empty(0.0, 0.0, tr); r.add_piece(rep, 1.0, 0.0); rows.push(r);
                    let mut r = Row2::empty(0.0, 0.0, tr); r.add_piece(rep, -1.0, 0.0); rows.push(r);
                    let mut r = Row2::empty(0.0, 0.0, tr); r.add_piece(rep, 0.0, 1.0); rows.push(r);
                    let mut r = Row2::empty(0.0, 0.0, tr); r.add_piece(rep, 0.0, -1.0); rows.push(r);
                }
            });
            if left {
                rows.push(Row2::empty(1.0, 0.0, 4.0 * tr));
                rows.push(Row2::empty(-1.0, 0.0, if shrink { 0.0 } else { 4.0 * tr }));
            } else {
                rows.push(Row2::empty(1.0, 0.0, if shrink { 0.0 } else { 4.0 * tr }));
                rows.push(Row2::empty(-1.0, 0.0, 4.0 * tr));
            }
            rows.push(Row2::empty(0.0, -1.0, 0.0));
            let mut q = vec![0.0; 2 * nf + 2];
            q[2 * nf] = if left { -1.0 } else { 1.0 };
            q[2 * nf + 1] = 1000.0;
            let lp = Lp2 { n: nf, rows, q };
            let tol = if pressure.is_some() { 1e-4 } else { (1e-3 * tr).clamp(1e-5, 1e-3) };
            let (x, _, dual) = lp.solve(tol)?;
            if let Some(weights) = pressure {
                for (row, z) in lp.rows.iter().zip(dual) {
                    if row.s < 0.0 && z > 0.0 {
                        if row.i != NONE { weights[row.i as usize] += 0.5 * z * row.a[0].hypot(row.a[1]); }
                        if row.j != NONE { weights[row.j as usize] += 0.5 * z * row.c[0].hypot(row.c[1]); }
                    }
                }
            }
            let g = |i: usize, c: usize| if i < froz { 0.0 } else { x[2 * (i - froz) + c] };
            return Some(State {
                c: (0..n).map(|i| [s.c[i][0] + g(i, 0), s.c[i][1] + g(i, 1)]).collect(),
                th: s.th.clone(),
                w: s.w,
                x: (if left { s.x.0 + x[2 * nf] } else { s.x.0 }, if !left { s.x.1 + x[2 * nf] } else { s.x.1 }),
            });
        }
        if free && own && use_opt {
            let froz = self.froz;
            let nf = n - froz;
            let left = self.walls.0;
            let mut pair_ids: Vec<(u32, u32)> = Vec::with_capacity(64);
            let mut rows: Vec<crate::lp::Row> = Vec::with_capacity(20 * nf + 256);
            let ix = |i: usize| i.saturating_sub(froz) as u32;
            let emit_pair = |rows: &mut Vec<crate::lp::Row>, pair_ids: &mut Vec<(u32, u32)>, i: usize, j: usize, pa_part: &crate::lp2::PartData, pb_part: &crate::lp2::PartData, ci: P2, cj: P2, m: P2, po: P2| {
                let x_id = pair_ids.len() as u32;
                pair_ids.push((ix(i), ix(j)));
                let t = [-m[1], m[0]];
                let (ra, rb) = (self.sh[self.id[i]].r, self.sh[self.id[j]].r);
                let mut ha_rel = f64::MIN;
                for v in &pa_part.v { let dv = dot(*v, m); if dv > ha_rel { ha_rel = dv; } }
                let mut hb_rel = f64::MAX;
                for v in &pb_part.v { let dv = dot(*v, m); if dv < hb_rel { hb_rel = dv; } }
                let half_gap = GAP * 0.5;
                for &u in &pa_part.v {
                    if dot(u, m) > ha_rel - reach {
                        let o = [u[0] + ci[0] - po[0], u[1] + ci[1] - po[1]];
                        let (pi, g) = if i >= froz { ((i - froz) as u32, [m[0], m[1], dot(m, [-u[1], u[0]]) / ra]) } else { (crate::lp::NONE, [0.0; 3]) };
                        rows.push(crate::lp::Row { i: pi, p: x_id, g, w: 0.0, s: -1.0, l: [dot(o, t) / 100.0, -1.0], b: -half_gap - dot(o, m) });
                    }
                }
                for &u in &pb_part.v {
                    if dot(u, m) < hb_rel + reach {
                        let o = [u[0] + cj[0] - po[0], u[1] + cj[1] - po[1]];
                        let (pj, g) = if j >= froz { ((j - froz) as u32, [-m[0], -m[1], -dot(m, [-u[1], u[0]]) / rb]) } else { (crate::lp::NONE, [0.0; 3]) };
                        rows.push(crate::lp::Row { i: pj, p: x_id, g, w: 0.0, s: -1.0, l: [-dot(o, t) / 100.0, 1.0], b: dot(o, m) - half_gap });
                    }
                }
                rows.push(crate::lp::Row { i: crate::lp::NONE, p: x_id, g: [0.0; 3], w: 0.0, s: 0.0, l: [1.0, 0.0], b: 10.0 });
                rows.push(crate::lp::Row { i: crate::lp::NONE, p: x_id, g: [0.0; 3], w: 0.0, s: 0.0, l: [-1.0, 0.0], b: 10.0 });
            };
            self.with_rot(s, |rps| {
                for i in 0..n {
                    let ci = s.c[i];
                    let bi = [rps[i].bb[0] + ci[0], rps[i].bb[1] + ci[1], rps[i].bb[2] + ci[0], rps[i].bb[3] + ci[1]];
                    for j in (i + 1).max(froz)..n {
                        let cj = s.c[j];
                        let bj = [rps[j].bb[0] + cj[0], rps[j].bb[1] + cj[1], rps[j].bb[2] + cj[0], rps[j].bb[3] + cj[1]];
                        if bi[0] > bj[2] + reach || bj[0] > bi[2] + reach || bi[1] > bj[3] + reach || bj[1] > bi[3] + reach { continue; }
                        if self.apart < f64::MAX {
                            if let (Some(ca), Some(cb)) = (&rps[i].conv, &rps[j].conv) {
                                let Some((d, m, po)) = crate::lp2::sep_part_shifted(ca, ci, cb, cj, reach) else { continue };
                                if d > self.apart {
                                    emit_pair(&mut rows, &mut pair_ids, i, j, ca, cb, ci, cj, m, po);
                                    continue;
                                }
                            }
                        }
                        for pa_part in &rps[i].parts {
                            let ba0 = pa_part.bb[0] + ci[0];
                            let ba1 = pa_part.bb[1] + ci[1];
                            let ba2 = pa_part.bb[2] + ci[0];
                            let ba3 = pa_part.bb[3] + ci[1];
                            for pb_part in &rps[j].parts {
                                if ba1 > pb_part.bb[3] + cj[1] + reach || pb_part.bb[1] + cj[1] > ba3 + reach
                                    || ba0 > pb_part.bb[2] + cj[0] + reach || pb_part.bb[0] + cj[0] > ba2 + reach { continue; }
                                let Some((_d, m, po)) = crate::lp2::sep_part_shifted(pa_part, ci, pb_part, cj, reach) else { continue };
                                emit_pair(&mut rows, &mut pair_ids, i, j, pa_part, pb_part, ci, cj, m, po);
                            }
                        }
                    }
                }
            });
            for i in froz..n {
                let rep = (i - froz) as u32;
                let r = self.sh[self.id[i]].r;
                let (sn, cs) = s.th[i].sin_cos();
                let ci = s.c[i];
                for p in &self.sh[self.id[i]].hull {
                    let ux = p[0] * cs - p[1] * sn;
                    let uy = p[0] * sn + p[1] * cs;
                    let vx = ux + ci[0];
                    let vy = uy + ci[1];
                    if vx < s.x.0 + reach { rows.push(crate::lp::Row { i: rep, p: crate::lp::NONE, g: [-1.0, 0.0, uy / r], w: if left { 1.0 } else { 0.0 }, s: -1.0, l: [0.0; 2], b: vx - s.x.0 }); }
                    if vx > s.x.1 - reach { rows.push(crate::lp::Row { i: rep, p: crate::lp::NONE, g: [1.0, 0.0, -uy / r], w: if left { 0.0 } else { -1.0 }, s: -1.0, l: [0.0; 2], b: s.x.1 - vx }); }
                    if vy < self.lo + reach { rows.push(crate::lp::Row { i: rep, p: crate::lp::NONE, g: [0.0, -1.0, -ux / r], w: 0.0, s: -1.0, l: [0.0; 2], b: vy - self.lo }); }
                    if vy > self.hi - reach { rows.push(crate::lp::Row { i: rep, p: crate::lp::NONE, g: [0.0, 1.0, ux / r], w: 0.0, s: -1.0, l: [0.0; 2], b: self.hi - vy }); }
                }
                for c in 0..3 {
                    let mut g1 = [0.0; 3]; g1[c] = 1.0;
                    let mut g2 = [0.0; 3]; g2[c] = -1.0;
                    rows.push(crate::lp::Row { i: rep, p: crate::lp::NONE, g: g1, w: 0.0, s: 0.0, l: [0.0; 2], b: tr });
                    rows.push(crate::lp::Row { i: rep, p: crate::lp::NONE, g: g2, w: 0.0, s: 0.0, l: [0.0; 2], b: tr });
                }
            }
            if left {
                rows.push(crate::lp::Row { i: crate::lp::NONE, p: crate::lp::NONE, g: [0.0; 3], w: 1.0, s: 0.0, l: [0.0; 2], b: 4.0 * tr });
                rows.push(crate::lp::Row { i: crate::lp::NONE, p: crate::lp::NONE, g: [0.0; 3], w: -1.0, s: 0.0, l: [0.0; 2], b: if shrink { 0.0 } else { 4.0 * tr } });
            } else {
                rows.push(crate::lp::Row { i: crate::lp::NONE, p: crate::lp::NONE, g: [0.0; 3], w: 1.0, s: 0.0, l: [0.0; 2], b: if shrink { 0.0 } else { 4.0 * tr } });
                rows.push(crate::lp::Row { i: crate::lp::NONE, p: crate::lp::NONE, g: [0.0; 3], w: -1.0, s: 0.0, l: [0.0; 2], b: 4.0 * tr });
            }
            rows.push(crate::lp::Row { i: crate::lp::NONE, p: crate::lp::NONE, g: [0.0; 3], w: 0.0, s: -1.0, l: [0.0; 2], b: 0.0 });
            let mut q = vec![0.0; 3 * nf + 2];
            q[3 * nf] = if left { -1.0 } else { 1.0 };
            q[3 * nf + 1] = 1000.0;
            let lp = crate::lp::Lp { n: nf, pairs: pair_ids, rows, q };
            let tol = if pressure.is_some() { 1e-4 } else { (1e-3 * tr).clamp(1e-5, 1e-3) };
            let (x, _, dual) = lp.solve_fast(tol)?;
            if let Some(weights) = pressure {
                for (row, z) in lp.rows.iter().zip(dual) {
                    if row.i != crate::lp::NONE && row.s < 0.0 && z > 0.0 {
                        weights[row.i as usize] += 0.5 * z * row.g[0].hypot(row.g[1]);
                    }
                }
            }
            let g = |i: usize, c: usize| if i < froz { 0.0 } else { x[3 * (i - froz) + c] };
            return Some(State {
                c: (0..n).map(|i| [s.c[i][0] + g(i, 0), s.c[i][1] + g(i, 1)]).collect(),
                th: (0..n).map(|i| s.th[i] + g(i, 2) / self.sh[self.id[i]].r).collect(),
                w: s.w,
                x: (if left { s.x.0 + x[3 * nf] } else { s.x.0 }, if !left { s.x.1 + x[3 * nf] } else { s.x.1 }),
            });
        }
        let pairs = self.pairs(s, reach);
        let (vw, sl) = (3 * n, 3 * n + 1);
        let nv = 3 * n + 2 + 2 * pairs.len() + 1;
        let vl = nv - 1; // left wall; the right wall uses `vw`
        let mut rows: Vec<crate::lp::Row> = Vec::with_capacity(if own { 16 * pairs.len() + 20 * n } else { 0 });
        let (froz, wall) = (self.froz, if self.walls.0 { vl } else { vw });
        let (mut ri, mut ci, mut va, mut b) = (vec![], vec![], vec![], vec![]);
        let mut add = |co: &[(usize, f64)], rhs: f64, slack: bool| {
            if own {
                let mut r = crate::lp::Row { i: crate::lp::NONE, p: crate::lp::NONE, g: [0.0; 3], w: 0.0, s: if slack { -1.0 } else { 0.0 }, l: [0.0; 2], b: rhs };
                for &(c, v) in co {
                    if c == wall { r.w = v; } else if c == vw || c == vl { if co.len() == 1 { return; } } // the other wall does not move
                    else if c == sl { r.s = v; }
                    else if c < 3 * n { if c / 3 >= froz { r.i = (c / 3 - froz) as u32; r.g[c % 3] = v; } else if co.len() == 1 { return; } }
                    else { r.p = ((c - 3 * n - 2) / 2) as u32; r.l[(c - 3 * n) % 2] = v; }
                }
                rows.push(r);
                return;
            }
            for &(c, v) in co { if v != 0.0 { ri.push(b.len()); ci.push(c); va.push(v); } }
            if slack { ri.push(b.len()); ci.push(sl); va.push(-1.0); }
            b.push(rhs);
        };
        for (x, p) in pairs.iter().enumerate() {
            let (ph, f0) = (3 * n + 2 + 2 * x, 3 * n + 3 + 2 * x);
            let (m, t) = (p.n, [-p.n[1], p.n[0]]);
            let ha = p.a.iter().map(|v| dot(*v, m)).fold(f64::MIN, f64::max);
            let hb = p.b.iter().map(|v| dot(*v, m)).fold(f64::MAX, f64::min);
            let (ra, rb) = (self.sh[self.id[p.i]].r, self.sh[self.id[p.j]].r);
            for v in p.a.iter().filter(|v| dot(**v, m) > ha - reach) {
                let u = [v[0] - s.c[p.i][0], v[1] - s.c[p.i][1]]; let o = [v[0] - p.o[0], v[1] - p.o[1]];
                add(&[(3 * p.i, m[0]), (3 * p.i + 1, m[1]), (3 * p.i + 2, dot(m, [-u[1], u[0]]) / ra), (ph, dot(o, t) / 100.0), (f0, -1.0)], -GAP / 2.0 - dot(o, m), true);
            }
            for v in p.b.iter().filter(|v| dot(**v, m) < hb + reach) {
                let u = [v[0] - p.k * s.w - s.c[p.j][0], v[1] - s.c[p.j][1]]; let o = [v[0] - p.o[0], v[1] - p.o[1]];
                add(&[(3 * p.j, -m[0]), (3 * p.j + 1, -m[1]), (3 * p.j + 2, -dot(m, [-u[1], u[0]]) / rb), (vw, -p.k * m[0]), (ph, -dot(o, t) / 100.0), (f0, 1.0)], dot(o, m) - GAP / 2.0, true);
            }
            add(&[(ph, 1.0)], 10.0, false); add(&[(ph, -1.0)], 10.0, false);
        }
        for i in 0..n {
            let r = self.sh[self.id[i]].r;
            if i >= self.froz { for v in pose(&self.sh[self.id[i]].hull, s.c[i], s.th[i]) {
                let ux = v[0] - s.c[i][0];
                if self.len {
                    let (x0, x1) = s.x;
                    let uy = v[1] - s.c[i][1];
                    if v[0] < x0 + reach { add(&[(3 * i, -1.0), (3 * i + 2, uy / r), (vl, 1.0)], v[0] - x0, true); }
                    if v[0] > x1 - reach { add(&[(3 * i, 1.0), (3 * i + 2, -uy / r), (vw, -1.0)], x1 - v[0], true); }
                }
                if v[1] < self.lo + reach { add(&[(3 * i + 1, -1.0), (3 * i + 2, -ux / r)], v[1] - self.lo, true); }
                if v[1] > self.hi - reach { add(&[(3 * i + 1, 1.0), (3 * i + 2, ux / r)], self.hi - v[1], true); }
            } }
            for c in 0..3 { let t = if (c == 2 && !free) || i < self.froz { 0.0 } else { tr }; add(&[(3 * i + c, 1.0)], t, false); add(&[(3 * i + c, -1.0)], t, false); }
        }
        let fixed = self.len && !self.walls.1;
        if !self.len || !self.walls.0 { add(&[(vl, 1.0)], 0.0, false); add(&[(vl, -1.0)], 0.0, false); }
        else { add(&[(vl, 1.0)], 4.0 * tr, false); add(&[(vl, -1.0)], if shrink { 0.0 } else { 4.0 * tr }, false); }
        add(&[(vw, 1.0)], if shrink || fixed { 0.0 } else { 4.0 * tr }, false);
        add(&[(vw, -1.0)], if fixed { 0.0 } else { if self.len { 4.0 * tr } else { (4.0 * tr).min((s.w - self.inst.min_w as f64).max(0.0)) } }, false);
        add(&[(sl, -1.0)], 0.0, false);
        if own {
            let nf = n - froz;
            let mut q = vec![0.0; 3 * nf + 2]; q[3 * nf] = if self.walls.0 { -1.0 } else { 1.0 }; q[3 * nf + 1] = 1000.0;
            let ix = |i: usize| i.saturating_sub(froz) as u32; // rows of fixed pieces have no piece variables, so their index does not matter
            let lp = crate::lp::Lp { n: nf, pairs: pairs.iter().map(|p| (ix(p.i), ix(p.j))).collect(), rows, q };
            let t1 = t0.elapsed().as_secs_f32();
            let y = lp.solve((1e-3 * tr).clamp(1e-5, 1e-3));
            if std::env::var("LPT").is_ok() { eprintln!("OWN tr {tr:.2} free pieces {nf} pairs {} rows {} build {t1:.3}s total {:.3}s {:?}", pairs.len(), lp.rows.len(), t0.elapsed().as_secs_f32(), y.as_ref().map(|y| (y.1, y.0[3 * nf], y.0[3 * nf + 1]))); }
            let x = y?.0;
            let g = |i: usize, c: usize| if i < froz { 0.0 } else { x[3 * (i - froz) + c] };
            return Some(State {
                c: (0..n).map(|i| [s.c[i][0] + g(i, 0), s.c[i][1] + g(i, 1)]).collect(),
                th: (0..n).map(|i| if free { s.th[i] + g(i, 2) / self.sh[self.id[i]].r } else { s.th[i] }).collect(),
                w: s.w,
                x: (if self.walls.0 { s.x.0 + x[3 * nf] } else { s.x.0 }, if self.walls.1 { s.x.1 + x[3 * nf] } else { s.x.1 }),
            });
        }
        let m = b.len();
        let a = CscMatrix::new_from_triplets(m, nv, ri, ci, va);
        let mut q = vec![0.0; nv]; q[vw] = 1.0; if self.walls.0 { q[vl] = -1.0; } q[sl] = 1000.0;
        let set = DefaultSettings { verbose: false, max_iter: 60, tol_gap_abs: ltol(), tol_gap_rel: ltol(), tol_feas: ltol() * 0.01, ..Default::default() };
        let mut lp = DefaultSolver::new(&CscMatrix::zeros((nv, nv)), &q, &a, &b, &[NonnegativeConeT(m)], set).ok()?;
        let t1 = t0.elapsed().as_secs_f32();
        lp.solve();
        if std::env::var("LPT").is_ok() { eprintln!("w {:.4} slack {:.6} LP tr {tr:.2} pieces {n} pairs {} rows {m} vars {nv} build {t1:.3}s total {:.3}s iter {} {:?}", if self.walls.0 { lp.solution.x[vl] } else { lp.solution.x[vw] }, lp.solution.x[sl], pairs.len(), t0.elapsed().as_secs_f32(), lp.solution.iterations, lp.solution.status); }
        if !matches!(lp.solution.status, SolverStatus::Solved | SolverStatus::AlmostSolved) { return None; }
        let x = &lp.solution.x;
        Some(State {
            c: (0..n).map(|i| [s.c[i][0] + x[3 * i], s.c[i][1] + x[3 * i + 1]]).collect(),
            th: (0..n).map(|i| if free { s.th[i] + x[3 * i + 2] / self.sh[self.id[i]].r } else { s.th[i] }).collect(),
            w: if self.len { s.w } else { s.w + x[vw] },
            x: (if self.walls.0 { s.x.0 + x[vl] } else { s.x.0 }, if self.walls.1 { s.x.1 + x[vw] } else { s.x.1 }),
        })
    }
}

fn ctx<'a>(inst: &'a Inst, pls: &[crate::inst::Pl], w: f32, len: Option<(f64, f64)>) -> (Ctx<'a>, State) {
    let sh: Vec<Shape> = if sparrow::sample::opt() {
        crate::lp2::with_cached_shapes(
            inst,
            || inst.items.iter().map(|it| {
                let v: Vec<P2> = it.shape_cd().vertices().iter().map(|p| [p.0 as f64, p.1 as f64]).collect();
                crate::lp2::CachedShape {
                    r: v.iter().map(|p| p[0].hypot(p[1])).fold(1.0, f64::max),
                    parts: convex_parts(&v),
                    conv: convex_hull(&v),
                    hull: v,
                }
            }).collect(),
            |cached| cached.iter().map(|s| Shape { conv: s.conv.clone(), hull: s.hull.clone(), parts: s.parts.clone(), r: s.r }).collect(),
        )
    } else {
        inst.items.iter().map(|it| {
            let v: Vec<P2> = it.shape_cd().vertices().iter().map(|p| [p.0 as f64, p.1 as f64]).collect();
            Shape { r: v.iter().map(|p| p[0].hypot(p[1])).fold(1.0, f64::max), parts: convex_parts(&v), conv: convex_hull(&v), hull: v }
        }).collect()
    };
    let h = SEP as f64 / 2.0 + 0.01;
    let s = State { c: pls.iter().map(|p| { let t = p.1.translation(); [t.0 as f64, t.1 as f64] }).collect(), th: pls.iter().map(|p| p.1.rotation() as f64).collect(), w: w as f64, x: len.unwrap_or((0.0, 0.0)) };
    (Ctx { inst, id: pls.iter().map(|p| p.0).collect(), sh, rot: std::cell::RefCell::new(vec![]), lo: h, hi: inst.w - 0.02 - h, len: len.is_some(), walls: (false, false), froz: 0, apart: f64::MAX }, s)
}

/// Try to remove the remaining small overlaps of a whole-fabric layout by moving all pieces together (linear programme minimising the
/// largest penetration). `stop` is polled between steps.
pub fn resolve(inst: &Inst, pls: &[crate::inst::Pl], stop: &dyn Fn() -> bool) -> Option<Vec<crate::inst::Pl>> {
    let h = SEP as f64 / 2.0 + 0.01;
    let (ctx, mut s) = ctx(inst, pls, 1e7, Some((h, inst.inner_l() as f64 - h)));
    let (v0, t0) = (ctx.viol(&s), Instant::now());
    let (mut v, mut tr, mut it) = (v0, 6.0f64, 0);
    while v >= 2e-3 && tr > 0.02 && it < 40 && !stop() {
        it += 1;
        let Some(c) = ctx.step(&s, tr, true) else { tr /= 3.0; continue };
        let nv = ctx.viol(&c);
        if nv < v * 0.98 { s = c; if nv > v * 0.7 { tr /= 1.5; } v = nv; } else { tr /= 3.0; }
    }
    if std::env::var("CMPLOG").is_ok() { eprintln!("RESOLVE pieces {} penetration {v0:.3} -> {v:.4} mm in {it} steps {:.2}s", pls.len(), t0.elapsed().as_secs_f32()); }
    (v < 2e-3).then(|| ctx.id.iter().enumerate().map(|(x, i)| (*i, DTransformation::new(s.th[x] as f32, (s.c[x][0] as f32, s.c[x][1] as f32)))).collect())
}

/// How much of the contact force keeping a compacted end's moving wall from advancing passes through
/// each free piece `0..(pls.len() - froz)` (0 = none, 1 = full wall load). Works for both fixed-angle
/// (2-DOF `Lp2`) and free-rotation (3-DOF `Lp`) ends.
pub fn forces(inst: &Inst, pls: &[crate::inst::Pl], l: f32, froz: usize, left: bool) -> Option<Vec<f64>> {
    let nf = pls.len().saturating_sub(froz);
    if nf == 0 { return None; }
    let h = SEP as f64 / 2.0 + 0.01;
    let (mut ctx, s) = ctx(inst, pls, 1e7, Some((h, l as f64 - h)));
    ctx.walls = (left, !left);
    ctx.froz = froz;
    ctx.apart = apart();
    let mut f = vec![0.0; nf];
    ctx.step_with(&s, 0.5, true, Some(&mut f))?;
    Some(f)
}

/// Shortens one end of a finite layout of length `l`: its pieces and its wall (`left` or right) move together, the first `froz` pieces are fixed.
/// Same order of pieces; returns how far the wall moved.
pub fn shorten(inst: &Inst, pls: &[crate::inst::Pl], l: f32, froz: usize, left: bool, tr0: f64, max_it: usize, stop: &dyn Fn() -> bool) -> (Vec<crate::inst::Pl>, f32) {
    let h = SEP as f64 / 2.0 + 0.01;
    let (mut ctx, mut s) = ctx(inst, pls, 1e7, Some((h, l as f64 - h)));
    ctx.walls = (left, !left); ctx.froz = froz; ctx.apart = apart();
    let len = |s: &State| s.x.1 - s.x.0;
    let (l0, t0, mut tr, mut it) = (len(&s), Instant::now(), tr0, 0);
    let linear_fixed = !inst.rots.is_empty() && sparrow::sample::opt();
    while tr > 0.05 && it < max_it && !stop() {
        it += 1;
        let Some(mut c) = ctx.step(&s, tr, true) else { tr /= 3.0; continue };
        let mut v = ctx.viol(&c);
        for _ in 0..3 {
            if v < 2e-3 { break; }
            let Some(c2) = ctx.step(&c, (2.0 * v).max(0.02), false) else { break };
            c = c2; v = ctx.viol(&c);
        }
        if v < 2e-3 && len(&c) < len(&s) - 1e-3 {
            let gain = len(&s) - len(&c);
            s = c;
            if linear_fixed && gain < 1e-3 && tr <= 1.5 { break; }
            if gain < 0.1 * tr { tr /= 2.0; }
        } else if linear_fixed && v < 2e-3 && tr <= 1.5 {
            break;
        } else {
            tr /= 3.0;
        }
    }
    if std::env::var("CMPLOG").is_ok() { eprintln!("SHORTEN pieces {} by {:.2} in {it} steps {:.2}s", pls.len(), l0 - len(&s), t0.elapsed().as_secs_f32()); }
    if len(&s) >= l0 - 1e-3 { return (pls.to_vec(), 0.0); }
    (ctx.id.iter().enumerate().map(|(x, i)| (*i, DTransformation::new(s.th[x] as f32, (s.c[x][0] as f32, s.c[x][1] as f32)))).collect(), (l0 - len(&s)) as f32)
}

/// Removes overlaps of one end by moving all its pieces and its wall together (the end may get longer). Returns the layout and how much longer
/// the end got; None when overlaps stay or the end would become longer than `max_l`.
pub fn repair(inst: &Inst, pls: &[crate::inst::Pl], l: f32, froz: usize, left: bool, tr0: f64, max_it: usize, max_l: f32, deep: f64, stop: &dyn Fn() -> bool) -> Option<(Vec<crate::inst::Pl>, f32)> {
    let h = SEP as f64 / 2.0 + 0.01;
    let (mut ctx, mut s) = ctx(inst, pls, 1e7, Some((h, l as f64 - h)));
    ctx.walls = (left, !left); ctx.froz = froz; ctx.apart = apart();
    let len = |s: &State| s.x.1 - s.x.0;
    let (l0, mut v, mut tr, mut it) = (len(&s), ctx.viol(&s), tr0, 0);
    let v0 = v;
    if v0 > deep { return None; }
    while v >= 2e-3 && it < max_it && tr > 0.02 && !stop() {
        it += 1;
        let Some(c) = ctx.step(&s, tr, false) else { tr /= 3.0; continue };
        let nv = ctx.viol(&c);
        if nv < v * 0.9 { s = c; v = nv; if v < tr / 4.0 { tr = (v * 2.0).max(0.02); } } else { tr /= 2.5; }
        if len(&s) - l0 + l as f64 > max_l as f64 { break; }
    }
    if std::env::var("LPT").is_ok() { eprintln!("REPAIR {v0:.2} -> {v:.4} in {it} steps, longer by {:.2}", len(&s) - l0); }
    (v < 2e-3 && len(&s) - l0 + l as f64 <= max_l as f64).then(|| (ctx.id.iter().enumerate().map(|(x, i)| (*i, DTransformation::new(s.th[x] as f32, (s.c[x][0] as f32, s.c[x][1] as f32)))).collect(), (len(&s) - l0) as f32))
}

/// Never returns a longer block than `b`
pub fn compact(inst: &Inst, b: &Block, deadline: Instant) -> Block {
    let (ctx, mut s) = ctx(inst, &b.pls, b.w, None);
    let v0 = ctx.viol(&s);
    let (w0, mut tr, mut it) = (s.w, 8.0, 0);
    let t0 = Instant::now();
    while Instant::now() < deadline && tr > 0.004 {
        it += 1;
        let Some(mut c) = ctx.step(&s, tr, true) else { tr /= 3.0; continue };
        let mut v = ctx.viol(&c);
        for _ in 0..3 { // repair linearisation errors with small moves of everything
            if v < 2e-3 { break; }
            let Some(c2) = ctx.step(&c, (2.0 * v).max(0.02), false) else { break };
            c = c2; v = ctx.viol(&c);
        }
        if v < 2e-3 && c.w < s.w - 1e-4 {
            if s.w - c.w < 0.1 * tr { tr /= 2.0; }
            s = c;
        } else { tr /= 3.0; }
    }
    if std::env::var("CMPLOG").is_ok() { eprintln!("COMPACT k{} parts {} start viol {v0:.4} density {:.3} -> {:.3} in {it} steps {:.2}s", b.k, ctx.id.iter().map(|i| ctx.sh[*i].parts.len()).sum::<usize>(), b.density(inst) * 100.0, b.density(inst) * 100.0 * w0 / s.w, t0.elapsed().as_secs_f32()); }
    if s.w >= w0 - 1e-4 { return b.clone(); }
    let w = s.w as f32;
    Block { k: b.k, w, pls: ctx.id.iter().enumerate().map(|(x, i)| (*i, DTransformation::new(s.th[x] as f32, ((s.c[x][0] as f32).rem_euclid(w), s.c[x][1] as f32)))).collect() }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// Blocking pieces carry contact force ~1.0 while loose pieces carry ~0.0, in both 45° (2-DOF) and free (3-DOF) modes.
    #[test]
    fn forces_identify_blocking_pieces() {
        let rot45: Vec<f64> = (0..8).map(|k| (45 * k) as f64).collect();
        for rots in [Some(rot45), None] {
            let inst = Inst::load_rot("../data/stress/example.json", rots).unwrap();
            let y = (inst.w / 2.0 - crate::inst::PAD) as f32;
            let rect = |x, y, a| (0, DTransformation::new(a, (x, y)));
            // Piece 0 is frozen at right end; piece 1 is sandwiched tightly between left wall (x=0) and frozen piece 0;
            // piece 2 floats freely far below with huge horizontal clearance.
            let l = 123.5f32;
            let mut pls = vec![
                rect(92.0, y, 0.0),         // fixed (froz = 1)
                rect(30.8, y, 0.0),         // free 0: carries wall force
                rect(55.0, y - 400.0, 0.0), // free 1: loose
            ];
            let (q, d) = shorten(&inst, &pls, l, 1, true, 4.0, 20, &|| false);
            let l = l - d;
            pls = q.into_iter().map(|(i, dt)| {
                let (x, y) = dt.translation();
                (i, DTransformation::new(dt.rotation(), (x - d, y)))
            }).collect();
            let f = forces(&inst, &pls, l, 1, true).expect("forces must solve");
            assert_eq!(f.len(), 2);
            assert!(f[0] > 0.5, "blocking piece should carry wall load, got {f:?}");
            assert!(f[1] < 0.05, "loose piece should carry ~0 load, got {f:?}");
        }
    }
}
