//! Simultaneous compaction of a periodic block: all pieces and the period move together (after Li & Milenkovic 1995, extended with
//! rotation). Sequential LP; every pair of nearby convex parts keeps a separating line whose angle and offset are variables too.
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

/// Length without the overflow care of `hypot`
#[inline(always)] fn len2(x: f64, y: f64) -> f64 { (x * x + y * y).sqrt() }

/// `sep` for polygons with known unit normals (`na`, `nb`: outward normal of the edge i -> i + 1, zero for a point edge) and `b` shifted by `dx`;
/// None as soon as they are known to be more than `max` apart
fn sep_within(a: &[P2], na: &[P2], b: &[P2], nb: &[P2], dx: f64, max: f64) -> Option<(f64, P2, P2)> {
    let mut best = (f64::MIN, [1.0, 0.0], [0.0, 0.0]);
    for (x, nx, sx, y, sy, sg) in [(a, na, 0.0, b, dx, 1.0), (b, nb, dx, a, 0.0, -1.0)] {
        for (p, n) in x.iter().zip(nx) {
            if n[0] == 0.0 && n[1] == 0.0 { continue; }
            let c0 = (p[0] + sx - sy) * n[0] + p[1] * n[1];
            let (mut g, mut c) = (f64::MAX, 0);
            for (k, w) in y.iter().enumerate() { let t = w[0] * n[0] + w[1] * n[1]; if t < g { g = t; c = k; } }
            let g = g - c0;
            if g > best.0 { if g > max { return None; } best = (g, [n[0] * sg, n[1] * sg], [y[c][0] + sy, y[c][1]]); }
        }
    }
    if best.0 <= 0.0 { return Some(best); }
    let mut d = (f64::MAX, [0.0; 2], [0.0; 2], 1.0);
    for (x, sx, y, ny, sy, sg) in [(a, 0.0, b, nb, dx, 1.0), (b, dx, a, na, 0.0, -1.0)] { // vertex of x against edge of y
        let s0 = sx - sy; // x in the coordinates of y
        for i in 0..y.len() {
            let (s, t) = (y[i], if i + 1 < y.len() { y[i + 1] } else { y[0] });
            let e = [t[0] - s[0], t[1] - s[1]];
            // only vertices on the outer side of an edge can be closest to it
            let (n, q) = (ny[i], 1.0 / dot(e, e).max(1e-18));
            for p in x {
                let r = [p[0] + s0 - s[0], p[1] - s[1]];
                let h = r[0] * n[0] + r[1] * n[1];
                if h < -1e-9 && (n[0] != 0.0 || n[1] != 0.0) { continue; }
                if h * h >= d.0 { continue; }
                let u = (dot(r, e) * q).clamp(0.0, 1.0);
                let c = [s[0] + u * e[0], s[1] + u * e[1]];
                let v = [s[0] + r[0], p[1]];
                let w = [c[0] - v[0], c[1] - v[1]];
                let l = dot(w, w);
                if l < d.0 { d = (l, w, [(v[0] + c[0]) / 2.0 + sy, (v[1] + c[1]) / 2.0], sg); }
            }
        }
    }
    let l = d.0.sqrt();
    if l > max { return None; }
    Some(if l < 1e-6 { best } else { (l, [d.1[0] / l * d.3, d.1[1] / l * d.3], d.2) })
}

struct Shape { conv: Vec<P2>, hull: Vec<P2>, parts: Vec<Vec<P2>>, r: f64, /** outward normals of the parts' edges */ nrm: Vec<Vec<P2>> }
impl Shape {
    fn new(v: Vec<P2>, r: f64) -> Self {
        let parts = convex_parts(&v);
        let nrm = parts.iter().map(|p| (0..p.len()).map(|i| { let (a, b) = (p[i], p[(i + 1) % p.len()]); let l = len2(b[0] - a[0], b[1] - a[1]); if l < 1e-9 { [0.0; 2] } else { [(b[1] - a[1]) / l, -(b[0] - a[0]) / l] } }).collect()).collect();
        Shape { conv: convex_hull(&v), parts, nrm, r, hull: v }
    }
}
/// All parts at their place: vertices and normals one after the other
struct Posed { v: Vec<P2>, n: Vec<P2>, /** first vertex, end, box of every part */ q: Vec<(u32, u32, [f64; 4])>, /** first part of every piece */ at: Vec<usize>, bb: Vec<[f64; 4]> }
#[derive(Clone)]
struct State { c: Vec<P2>, th: Vec<f64>, w: f64 }
struct Pair { i: usize, j: usize, k: f64, /** parts of i and j */ a: usize, b: usize, n: P2, o: P2 }

/// `len`: Some(x limits) for the finite fabric, None for a periodic block
/// rf: pairs within rf * trust region + 1 mm are considered; tr0: first trust region; jig: rounds of random pushes at fixed length; seed
#[derive(Clone, Copy)]
pub struct Opt { pub rf: f64, pub tr0: f64, pub jig: usize, pub seed: u64, /* give up when the period will clearly stay above this */ pub goal: f64, /* last trust region */ pub tr1: f64, /* first remove overlaps up to this depth (mm); the period may grow */ pub deep: f64, /* keep a 180-degree symmetric block symmetric: half of the variables */ pub sym: bool, /* overlaps below this share of the trust region are repaired by the next step */ pub lazy: f64, /* accuracy of one step relative to the trust region */ pub ltol: f64, /* a block that stops gaining before it is shorter than this is not polished further (0: always polished) */ pub base: f64 }
impl Default for Opt { fn default() -> Self { Opt { rf: 1.5, tr0: 8.0, jig: 0, seed: 1, goal: f64::MAX, tr1: 0.004, deep: 0.0, sym: false, lazy: 0.0, ltol: 1e-3, base: 0.0 } } }
/// Piece x of a 180-degree symmetric block: representative number `r` itself (`m` None) or its image at (m * w - x, H - y)
#[derive(Clone, Copy)]
struct Half { r: usize, of: usize, m: Option<f64> }
/// Row building and separation test by LVThuc (feat/rot45-opt); OPTC=1
pub fn optc() -> bool { static V: std::sync::OnceLock<bool> = std::sync::OnceLock::new(); *V.get_or_init(|| std::env::var("OPTC").is_ok_and(|v| v == "1")) }
fn convex_hull(v: &[P2]) -> Vec<P2> {
    let mut p = v.to_vec();
    p.sort_by(|a, b| a[0].total_cmp(&b[0]).then(a[1].total_cmp(&b[1])));
    let half = |it: &mut dyn Iterator<Item = &P2>| {
        let mut h: Vec<P2> = vec![];
        for &q in it {
            while h.len() > 1 && cross(h[h.len() - 2], h[h.len() - 1], q) <= 1e-9 { h.pop(); }
            h.push(q);
        }
        h.pop();
        h
    };
    let mut a = half(&mut p.iter());
    a.extend(half(&mut p.iter().rev()));
    a
}
#[derive(Default)]
struct RotPiece {
    th: f64,
    conv: Option<crate::lp2::PartData>,
    parts: Vec<crate::lp2::PartData>,
    hull_bb: [f64; 4],
    bb: [f64; 4],
}

#[derive(Default)]
struct RotSlot {
    sh_ptr: usize,
    pieces: Vec<RotPiece>,
}

#[derive(Default)]
struct RotCache {
    slots: [RotSlot; 2],
}
struct Ctx<'a> { rot: std::cell::RefCell<RotCache>, sym: Option<Vec<Half>>, o: Opt, inst: &'a Inst, id: Vec<usize>, sh: Vec<Shape>, lo: f64, hi: f64, len: Option<(f64, f64)>, /* the right wall is at State::w and moves; every piece follows it in proportion to its x */ sheet: bool, /* smallest distance of two shapes */ gap: f64 }

fn pose(v: &[P2], c: P2, th: f64) -> Vec<P2> { let (s, k) = th.sin_cos(); v.iter().map(|p| [p[0] * k - p[1] * s + c[0], p[0] * s + p[1] * k + c[1]]).collect() }
fn bbox(v: &[P2]) -> [f64; 4] { v.iter().fold([f64::MAX, f64::MAX, f64::MIN, f64::MIN], |b, p| [b[0].min(p[0]), b[1].min(p[1]), b[2].max(p[0]), b[3].max(p[1])]) }
fn far(a: &[f64; 4], b: &[f64; 4], dx: f64, r: f64) -> bool { a[0] > b[2] + dx + r || b[0] + dx > a[2] + r || a[1] > b[3] + r || b[1] > a[3] + r }

/// Cost of one mm of overlap against one mm of length (LPP)
fn price() -> f64 { static P: std::sync::OnceLock<f64> = std::sync::OnceLock::new(); *P.get_or_init(|| std::env::var("LPP").ok().and_then(|v| v.parse().ok()).unwrap_or(if crate::block::quick() { 100.0 } else { 1000.0 })) }

impl Ctx<'_> {
    /// Finds the partners of a 180-degree symmetric block and makes the symmetry exact; false if a piece has no partner
    fn find_sym(&mut self, s: &mut State) -> bool {
        let (n, h, pi) = (self.id.len(), self.lo + self.hi, std::f64::consts::PI);
        let mut v = vec![Half { r: usize::MAX, of: 0, m: None }; n]; let mut nr = 0;
        for i in 0..n { if v[i].r == usize::MAX {
            let d = |j: usize| { let x = s.c[i][0] + s.c[j][0]; let a = s.th[i] + pi - s.th[j]; (x - (x / s.w).round() * s.w).abs() + (h - s.c[i][1] - s.c[j][1]).abs() + a.sin().hypot(1.0 - a.cos()) * self.sh[self.id[i]].r };
            let Some(j) = (i + 1..n).filter(|&j| v[j].r == usize::MAX && self.id[j] == self.id[i]).min_by(|a, b| d(*a).total_cmp(&d(*b))) else { return false };
            if d(j) > 0.5 { return false; }
            v[i] = Half { r: nr, of: i, m: None }; v[j] = Half { r: nr, of: i, m: Some(((s.c[i][0] + s.c[j][0]) / s.w).round()) }; nr += 1;
        } }
        self.sym = Some(v); self.mirror(s); true
    }
    fn mirror(&self, s: &mut State) {
        if let Some(v) = &self.sym { for (i, p) in v.iter().enumerate() { if let Some(m) = p.m { s.c[i] = [m * s.w - s.c[p.of][0], self.lo + self.hi - s.c[p.of][1]]; s.th[i] = s.th[p.of] + std::f64::consts::PI; } } }
    }
    fn posed(&self, s: &State) -> Posed {
        let n = self.id.len();
        let nv = self.id.iter().map(|i| self.sh[*i].parts.iter().map(|p| p.len()).sum::<usize>()).sum();
        let mut o = Posed { v: Vec::with_capacity(nv), n: Vec::with_capacity(nv), q: vec![], at: Vec::with_capacity(n + 1), bb: Vec::with_capacity(n) };
        for i in 0..n {
            o.at.push(o.q.len());
            let (sh, c, (sn, cs)) = (&self.sh[self.id[i]], s.c[i], s.th[i].sin_cos());
            let mut all = [f64::MAX, f64::MAX, f64::MIN, f64::MIN];
            for (p, m) in sh.parts.iter().zip(&sh.nrm) {
                let a = o.v.len() as u32;
                let mut b = [f64::MAX, f64::MAX, f64::MIN, f64::MIN];
                for w in p { let t = [w[0] * cs - w[1] * sn + c[0], w[0] * sn + w[1] * cs + c[1]]; b = [b[0].min(t[0]), b[1].min(t[1]), b[2].max(t[0]), b[3].max(t[1])]; o.v.push(t); }
                o.n.extend(m.iter().map(|w| [w[0] * cs - w[1] * sn, w[0] * sn + w[1] * cs]));
                o.q.push((a, o.v.len() as u32, b));
                all = [all[0].min(b[0]), all[1].min(b[1]), all[2].max(b[2]), all[3].max(b[3])];
            }
            o.bb.push(all);
        }
        o.at.push(o.q.len());
        o
    }
    /// Calls `f` for every two parts at most `reach` apart: pieces, periods between them, parts, distance, normal, point between
    fn scan(&self, s: &State, q: &Posed, reach: f64, mut f: impl FnMut(usize, usize, i64, usize, usize, (f64, P2, P2))) {
        let n = self.id.len();
        for i in 0..n { for j in i..n {
            let (bi, bj) = (&q.bb[i], &q.bb[j]);
            if bi[1] > bj[3] + reach || bj[1] > bi[3] + reach { continue; }
            let k0 = ((bi[0] - reach - bj[2]) / s.w).ceil() as i64;
            let k1 = ((bi[2] + reach - bj[0]) / s.w).floor() as i64;
            let (k0, k1) = if self.len.is_some() { if i == j { continue } else { (0, 0) } } else { (k0, k1) };
            if k0 > k1 { continue; }
            if let Some(v) = &self.sym { // the image of this pair is the same constraint
                let (a, b) = (v[i], v[j]);
                if (if a.r <= b.r { a.m } else { b.m }).is_some() && (a.r != b.r || i == j) { continue; }
            }
            for k in k0..=k1 {
                if i == j && k <= 0 { continue; }
                let dx = k as f64 * s.w;
                if far(bi, bj, dx, reach) { continue; }
                for a in q.at[i]..q.at[i + 1] {
                    let (a0, a1, ba) = &q.q[a];
                    if far(ba, bj, dx, reach) { continue; }
                    let ra = *a0 as usize..*a1 as usize;
                    for b in q.at[j]..q.at[j + 1] {
                        let (b0, b1, bx) = &q.q[b];
                        if far(ba, bx, dx, reach) { continue; }
                        let rb = *b0 as usize..*b1 as usize;
                        if let Some(r) = sep_within(&q.v[ra.clone()], &q.n[ra.clone()], &q.v[rb.clone()], &q.n[rb], dx, reach) { f(i, j, k, a, b, r); }
                    }
                }
            }
        } }
    }
    fn pairs(&self, s: &State, q: &Posed, reach: f64) -> Vec<Pair> {
        let mut out = vec![];
        self.scan(s, q, reach, |i, j, k, a, b, (_, n, o)| out.push(Pair { i, j, k: k as f64, a, b, n, o }));
        out
    }
    fn viol(&self, s: &State) -> f64 { let t = sparrow::prof::now(); let r = if optc() { self.viol_fast(s) } else { self.viol_(s) }; sparrow::prof::add(21, t); r }
    /// Populate or reuse pre-rotated `PartData` for all pieces in `s`.
    /// Under fixed orientations (`--rot45 --opt`), each piece is rotated at most once per `Ctx`.
    fn with_rot<R>(&self, s: &State, f: impl FnOnce(&[RotPiece]) -> R) -> R {
        let mut cache = self.rot.borrow_mut();
        let ptr = self.sh.as_ptr() as usize;
        let slot_idx = if cache.slots[0].sh_ptr == ptr {
            0
        } else if cache.slots[1].sh_ptr == ptr {
            1
        } else if cache.slots[0].sh_ptr == 0 {
            0
        } else {
            1
        };
        let slot = &mut cache.slots[slot_idx];
        let n = self.id.len();
        if slot.sh_ptr != ptr || slot.pieces.len() != n {
            slot.sh_ptr = ptr;
            slot.pieces.clear();
            slot.pieces.resize_with(n, || RotPiece { th: f64::NAN, ..Default::default() });
        }
        for i in 0..n {
            let rp = &mut slot.pieces[i];
            let th = s.th[i];
            if rp.th != th {
                let sh = &self.sh[self.id[i]];
                if rp.parts.len() == sh.parts.len() {
                    for (pd, verts) in rp.parts.iter_mut().zip(&sh.parts) {
                        pd.set_rot(verts, th);
                    }
                } else {
                    rp.parts = sh.parts.iter().map(|v| crate::lp2::PartData::from_rot(v, th)).collect();
                }
                if sh.parts.len() > 1 && !sh.conv.is_empty() {
                    match &mut rp.conv {
                        Some(cv) => cv.set_rot(&sh.conv, th),
                        None => rp.conv = Some(crate::lp2::PartData::from_rot(&sh.conv, th)),
                    }
                } else {
                    rp.conv = None;
                }
                let mut bb = [f64::MAX, f64::MAX, f64::MIN, f64::MIN];
                for pd in &rp.parts {
                    bb[0] = bb[0].min(pd.bb[0]);
                    bb[1] = bb[1].min(pd.bb[1]);
                    bb[2] = bb[2].max(pd.bb[2]);
                    bb[3] = bb[3].max(pd.bb[3]);
                }
                rp.bb = bb;
                let (sn, cs) = th.sin_cos();
                let mut hbb = [f64::MAX, f64::MAX, f64::MIN, f64::MIN];
                for p in &sh.hull {
                    let x = p[0] * cs - p[1] * sn;
                    let y = p[0] * sn + p[1] * cs;
                    hbb[0] = hbb[0].min(x);
                    hbb[1] = hbb[1].min(y);
                    hbb[2] = hbb[2].max(x);
                    hbb[3] = hbb[3].max(y);
                }
                rp.hull_bb = hbb;
                rp.th = th;
            }
        }
        f(&slot.pieces)
    }
    /// Zero-allocation exact violation check under `--opt`.
    fn viol_fast(&self, s: &State) -> f64 {
        self.with_rot(s, |rps| {
            let n = self.id.len();
            let gap = self.gap;
            let mut max_v = 0.0f64;
            for i in 0..n {
                let ci = s.c[i];
                let hb = rps[i].hull_bb;
                let b = [hb[0] + ci[0], hb[1] + ci[1], hb[2] + ci[0], hb[3] + ci[1]];
                let mut v = (self.lo - b[1]).max(b[3] - self.hi);
                if let Some(l) = self.len {
                    v = v.max(l.0 - b[0]).max(b[2] - if self.sheet { s.w } else { l.1 });
                }
                if v > max_v { max_v = v; }
            }
            for i in 0..n {
                let ci = s.c[i];
                let bi = [rps[i].bb[0] + ci[0], rps[i].bb[1] + ci[1], rps[i].bb[2] + ci[0], rps[i].bb[3] + ci[1]];
                for j in i..n {
                    let (k0, k1) = if self.len.is_some() {
                        if i == j { continue } else { (0, 0) }
                    } else {
                        let cj = s.c[j];
                        let bj0 = rps[j].bb[0] + cj[0];
                        let bj2 = rps[j].bb[2] + cj[0];
                        (((bi[0] - gap - bj2) / s.w).ceil() as i64, ((bi[2] + gap - bj0) / s.w).floor() as i64)
                    };
                    if let Some(v) = &self.sym {
                        let (a, b) = (v[i], v[j]);
                        if (if a.r <= b.r { a.m } else { b.m }).is_some() && (a.r != b.r || i == j) { continue; }
                    }
                    let cj = s.c[j];
                    let bj = [rps[j].bb[0] + cj[0], rps[j].bb[1] + cj[1], rps[j].bb[2] + cj[0], rps[j].bb[3] + cj[1]];
                    if bi[1] > bj[3] + gap || bj[1] > bi[3] + gap { continue; }
                    for k in k0..=k1 {
                        if i == j && k <= 0 { continue; }
                        let dx = k as f64 * s.w;
                        if bi[0] > bj[2] + dx + gap || bj[0] + dx > bi[2] + gap { continue; }
                        let pb = [cj[0] + dx, cj[1]];
                        if rps[i].parts.len() * rps[j].parts.len() > 1 {
                            let ca = rps[i].conv.as_ref().unwrap_or(&rps[i].parts[0]);
                            let cb = rps[j].conv.as_ref().unwrap_or(&rps[j].parts[0]);
                            if crate::lp2::sep_sat_far(ca, ci, cb, pb, gap) { continue; }
                        }
                        for pa_part in &rps[i].parts {
                            let ba0 = pa_part.bb[0] + ci[0];
                            let ba1 = pa_part.bb[1] + ci[1];
                            let ba2 = pa_part.bb[2] + ci[0];
                            let ba3 = pa_part.bb[3] + ci[1];
                            for pb_part in &rps[j].parts {
                                if ba1 > pb_part.bb[3] + pb[1] + gap || pb_part.bb[1] + pb[1] > ba3 + gap
                                    || ba0 > pb_part.bb[2] + pb[0] + gap || pb_part.bb[0] + pb[0] > ba2 + gap { continue; }
                                // Only need to check if distance < gap - max_v (any larger distance cannot raise max_v!)
                                let lim = gap - max_v;
                                if let Some(d) = crate::lp2::sep_part_dist_lt(pa_part, ci, pb_part, pb, lim) {
                                    let viol = gap - d;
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
    /// Zero-allocation 3-DOF LP step (`--opt` with free rotation): uses precomputed convex-part
    /// normals, early SAT exit, and convex-hull pre-filtering without allocating `Vec<Pair>`.
    fn solve_step_3dof_fast(&self, s: &State, tr: f64, shrink: bool, dir: Option<&[f64]>, pressure: Option<&mut [f64]>) -> Option<State> {
        let n = self.id.len();
        let reach = self.o.rf * tr + 1.0 + self.gap;
        let nr = if self.sym.is_some() { n / 2 } else { n };
        let ix = |i: usize| self.sym.as_ref().map_or(i, |h| h[i].r) as u32;
        let mut pair_ids: Vec<(u32, u32)> = Vec::with_capacity(64);
        let mut rows: Vec<crate::lp::Row> = Vec::with_capacity(20 * n + 512);
        let push_row = |rows: &mut Vec<crate::lp::Row>, piece: Option<usize>, g: [f64; 3], mut w: f64, slack: bool, pair: u32, l: [f64; 2], rhs: f64| {
            let mut r = crate::lp::Row { i: crate::lp::NONE, p: pair, g, w, s: if slack { -1.0 } else { 0.0 }, l, b: rhs };
            if let Some(x) = piece {
                if let Some(h) = &self.sym {
                    r.i = h[x].r as u32;
                    if let Some(m) = h[x].m {
                        w += m * r.g[0];
                        r.w = w;
                        r.g[0] = -r.g[0];
                        r.g[1] = -r.g[1];
                    }
                } else {
                    r.i = x as u32;
                }
            }
            rows.push(r);
        };
        self.with_rot(s, |rps| {
            for i in 0..n {
                let ci = s.c[i];
                let bi = [rps[i].bb[0] + ci[0], rps[i].bb[1] + ci[1], rps[i].bb[2] + ci[0], rps[i].bb[3] + ci[1]];
                let ra = self.sh[self.id[i]].r;
                for j in i..n {
                    let (k0, k1) = if self.len.is_some() {
                        if i == j { continue } else { (0, 0) }
                    } else {
                        let cj = s.c[j];
                        let bj0 = rps[j].bb[0] + cj[0];
                        let bj2 = rps[j].bb[2] + cj[0];
                        (((bi[0] - reach - bj2) / s.w).ceil() as i64, ((bi[2] + reach - bj0) / s.w).floor() as i64)
                    };
                    if let Some(v) = &self.sym {
                        let (a, b) = (v[i], v[j]);
                        if (if a.r <= b.r { a.m } else { b.m }).is_some() && (a.r != b.r || i == j) { continue; }
                    }
                    let cj = s.c[j];
                    let bj = [rps[j].bb[0] + cj[0], rps[j].bb[1] + cj[1], rps[j].bb[2] + cj[0], rps[j].bb[3] + cj[1]];
                    if bi[1] > bj[3] + reach || bj[1] > bi[3] + reach { continue; }
                    let rb = self.sh[self.id[j]].r;
                    for k in k0..=k1 {
                        if i == j && k <= 0 { continue; }
                        let dx = k as f64 * s.w;
                        if bi[0] > bj[2] + dx + reach || bj[0] + dx > bi[2] + reach { continue; }
                        let pb = [cj[0] + dx, cj[1]];
                        if rps[i].parts.len() * rps[j].parts.len() > 1 {
                            let ca = rps[i].conv.as_ref().unwrap_or(&rps[i].parts[0]);
                            let cb = rps[j].conv.as_ref().unwrap_or(&rps[j].parts[0]);
                            if crate::lp2::sep_sat_far(ca, ci, cb, pb, reach) { continue; }
                        }
                        for pa_part in &rps[i].parts {
                            let ba0 = pa_part.bb[0] + ci[0];
                            let ba1 = pa_part.bb[1] + ci[1];
                            let ba2 = pa_part.bb[2] + ci[0];
                            let ba3 = pa_part.bb[3] + ci[1];
                            for pb_part in &rps[j].parts {
                                if ba1 > pb_part.bb[3] + pb[1] + reach || pb_part.bb[1] + pb[1] > ba3 + reach
                                    || ba0 > pb_part.bb[2] + pb[0] + reach || pb_part.bb[0] + pb[0] > ba2 + reach { continue; }
                                let Some((_d, m, po)) = crate::lp2::sep_part_shifted(pa_part, ci, pb_part, pb, reach) else { continue };
                                let x_id = pair_ids.len() as u32;
                                pair_ids.push((ix(i), ix(j)));
                                let t = [-m[1], m[0]];
                                let mut ha_rel = f64::MIN;
                                for v in &pa_part.v { let dv = dot(*v, m); if dv > ha_rel { ha_rel = dv; } }
                                let mut hb_rel = f64::MAX;
                                for v in &pb_part.v { let dv = dot(*v, m); if dv < hb_rel { hb_rel = dv; } }
                                let half_gap = self.gap * 0.5;
                                for &u in &pa_part.v {
                                    if dot(u, m) > ha_rel - reach {
                                        let o = [u[0] + ci[0] - po[0], u[1] + ci[1] - po[1]];
                                        push_row(&mut rows, Some(i), [m[0], m[1], dot(m, [-u[1], u[0]]) / ra], 0.0, true, x_id, [dot(o, t) / 100.0, -1.0], -half_gap - dot(o, m));
                                    }
                                }
                                let kf = k as f64;
                                for &u in &pb_part.v {
                                    if dot(u, m) < hb_rel + reach {
                                        let o = [u[0] + pb[0] - po[0], u[1] + pb[1] - po[1]];
                                        push_row(&mut rows, Some(j), [-m[0], -m[1], -dot(m, [-u[1], u[0]]) / rb], -kf * m[0], true, x_id, [-dot(o, t) / 100.0, 1.0], dot(o, m) - half_gap);
                                    }
                                }
                                push_row(&mut rows, None, [0.0; 3], 0.0, false, x_id, [1.0, 0.0], 10.0);
                                push_row(&mut rows, None, [0.0; 3], 0.0, false, x_id, [-1.0, 0.0], 10.0);
                            }
                        }
                    }
                }
            }
        });
        for i in 0..n {
            if self.sym.as_ref().is_some_and(|h| h[i].m.is_some()) { continue; }
            let r = self.sh[self.id[i]].r;
            let (sn, cs) = s.th[i].sin_cos();
            let ci = s.c[i];
            for p in &self.sh[self.id[i]].hull {
                let ux = p[0] * cs - p[1] * sn;
                let uy = p[0] * sn + p[1] * cs;
                let vx = ux + ci[0];
                let vy = uy + ci[1];
                if let Some((x0, x1)) = self.len {
                    let x1 = if self.sheet { s.w } else { x1 };
                    if vx < x0 + reach { push_row(&mut rows, Some(i), [-1.0, 0.0, uy / r], 0.0, true, crate::lp::NONE, [0.0; 2], vx - x0); }
                    if vx > x1 - reach { push_row(&mut rows, Some(i), [1.0, 0.0, -uy / r], if self.sheet { -1.0 } else { 0.0 }, true, crate::lp::NONE, [0.0; 2], x1 - vx); }
                }
                if vy < self.lo + reach { push_row(&mut rows, Some(i), [0.0, -1.0, -ux / r], 0.0, true, crate::lp::NONE, [0.0; 2], vy - self.lo); }
                if vy > self.hi - reach { push_row(&mut rows, Some(i), [0.0, 1.0, ux / r], 0.0, true, crate::lp::NONE, [0.0; 2], self.hi - vy); }
            }
            for c in 0..3 {
                let f = if self.sheet && c == 0 { s.c[i][0] / s.w } else { 0.0 };
                let mut g1 = [0.0; 3]; g1[c] = 1.0;
                let mut g2 = [0.0; 3]; g2[c] = -1.0;
                push_row(&mut rows, Some(i), g1, -f, false, crate::lp::NONE, [0.0; 2], tr);
                push_row(&mut rows, Some(i), g2, f, false, crate::lp::NONE, [0.0; 2], tr);
            }
        }
        let fixed = self.len.is_some() && !self.sheet;
        push_row(&mut rows, None, [0.0; 3], 1.0, false, crate::lp::NONE, [0.0; 2], if shrink || fixed { 0.0 } else { 4.0 * tr });
        push_row(&mut rows, None, [0.0; 3], -1.0, false, crate::lp::NONE, [0.0; 2], if fixed { 0.0 } else if self.sheet { 20.0 * tr } else { (4.0 * tr).min((s.w - self.inst.min_w as f64).max(0.0)) });
        rows.push(crate::lp::Row { i: crate::lp::NONE, p: crate::lp::NONE, g: [0.0; 3], w: 0.0, s: -1.0, l: [0.0; 2], b: 0.0 });
        let mut g = vec![0.0; 3 * nr + 2]; g[3 * nr] = 1.0; g[3 * nr + 1] = if self.len.is_some() { 1000.0 } else { price() };
        if let (Some(d), None) = (dir, &self.sym) { for (i, v) in d.iter().enumerate() { g[i] = *v; } }
        let lp = crate::lp::Lp { n: nr, pairs: pair_ids, rows, q: g };
        let (x, _, dual) = lp.solve_fast((self.o.ltol * tr).clamp(1e-5, if self.sheet { 1.0 } else if self.o.base > 0.0 { 0.1 } else { self.o.ltol }))?;
        if let Some(weights) = pressure {
            for (row, z) in lp.rows.iter().zip(dual) {
                if row.i != crate::lp::NONE && row.s < 0.0 {
                    weights[row.i as usize] += z.max(0.0);
                }
            }
        }
        let at = |i: usize| 3 * ix(i) as usize;
        let mut t = State {
            c: (0..n).map(|i| [s.c[i][0] + x[at(i)], s.c[i][1] + x[at(i) + 1]]).collect(),
            th: (0..n).map(|i| s.th[i] + x[at(i) + 2] / self.sh[self.id[i]].r).collect(),
            w: s.w + x[3 * nr],
        };
        self.mirror(&mut t);
        Some(t)
    }
    fn viol_(&self, s: &State) -> f64 {
        let mut p = 0.0f64;
        self.scan(s, &self.posed(s), self.gap, |_, _, _, _, _, r| p = p.max(self.gap - r.0));
        (0..self.id.len()).map(|i| { let b = bbox(&pose(&self.sh[self.id[i]].hull, s.c[i], s.th[i])); (self.lo - b[1]).max(b[3] - self.hi).max(self.len.map_or(f64::MIN, |l| (l.0 - b[0]).max(b[2] - if self.sheet { s.w } else { l.1 }))) }).fold(p, f64::max)
    }
    /// One LP step inside a trust region of `tr` mm
    fn step(&self, s: &State, tr: f64, shrink: bool) -> Option<State> { self.step_dir(s, tr, shrink, None) }
    /// `dir`: push every piece in the given direction (x, y, turn) instead of only shortening the period
    fn step_dir(&self, s: &State, tr: f64, shrink: bool, dir: Option<&[f64]>) -> Option<State> {
        if optc() && self.inst.rots.is_empty() { return self.solve_step_3dof_fast(s, tr, shrink, dir, None); }
        let n = self.id.len();
        let t0 = Instant::now();
        let reach = self.o.rf * tr + 1.0 + self.gap;
        let tp = sparrow::prof::now();
        let posed = self.posed(s);
        let part = |a: usize| &posed.v[posed.q[a].0 as usize..posed.q[a].1 as usize];
        let pairs = self.pairs(s, &posed, reach);
        sparrow::prof::add(15, tp); let tp = sparrow::prof::now();
        let free = self.inst.rots.is_empty();
        let (vw, sl) = (3 * n, 3 * n + 1);
        let nv = 3 * n + 2 + 2 * pairs.len();
        let (mut ri, mut ci, mut va, mut b) = (vec![], vec![], vec![], vec![]);
        let old = std::env::var("CLARABEL").is_ok();
        let mut rows: Vec<crate::lp::Row> = Vec::with_capacity(16 * pairs.len() + 20 * n);
        let mut add = |co: &[(usize, f64)], rhs: f64, slack: bool| {
            let mut img = None;
            let mut r = crate::lp::Row { i: crate::lp::NONE, p: crate::lp::NONE, g: [0.0; 3], w: 0.0, s: if slack { -1.0 } else { 0.0 }, l: [0.0; 2], b: rhs };
            for &(c, v) in co {
                if c < 3 * n { let x = c / 3; r.g[c % 3] = v; r.i = match &self.sym { Some(h) => { img = h[x].m; h[x].r as u32 } None => x as u32 }; } else if c == vw { r.w = v; } else if c == sl { r.s = v; } else { r.p = ((c - 3 * n - 2) / 2) as u32; r.l[(c - 3 * n) % 2] = v; }
            }
            if let Some(m) = img { r.w += m * r.g[0]; r.g[0] = -r.g[0]; r.g[1] = -r.g[1]; } // an image moves opposite to its representative
            rows.push(r);
            if !old { return; }
            for &(c, v) in co { if v != 0.0 { ri.push(b.len()); ci.push(c); va.push(v); } }
            if slack { ri.push(b.len()); ci.push(sl); va.push(-1.0); }
            b.push(rhs);
        };
        for (x, p) in pairs.iter().enumerate() {
            let (ph, f0) = (3 * n + 2 + 2 * x, 3 * n + 3 + 2 * x);
            let (m, t) = (p.n, [-p.n[1], p.n[0]]);
            let (pa, pb, dx) = (part(p.a), part(p.b), p.k * s.w);
            let ha = pa.iter().map(|v| dot(*v, m)).fold(f64::MIN, f64::max);
            let hb = pb.iter().map(|v| dot([v[0] + dx, v[1]], m)).fold(f64::MAX, f64::min);
            let (ra, rb) = (self.sh[self.id[p.i]].r, self.sh[self.id[p.j]].r);
            for v in pa.iter().filter(|v| dot(**v, m) > ha - reach) {
                let u = [v[0] - s.c[p.i][0], v[1] - s.c[p.i][1]]; let o = [v[0] - p.o[0], v[1] - p.o[1]];
                add(&[(3 * p.i, m[0]), (3 * p.i + 1, m[1]), (3 * p.i + 2, dot(m, [-u[1], u[0]]) / ra), (ph, dot(o, t) / 100.0), (f0, -1.0)], -self.gap / 2.0 - dot(o, m), true);
            }
            for v in pb.iter().map(|v| [v[0] + dx, v[1]]).filter(|v| dot(*v, m) < hb + reach) {
                let u = [v[0] - dx - s.c[p.j][0], v[1] - s.c[p.j][1]]; let o = [v[0] - p.o[0], v[1] - p.o[1]];
                add(&[(3 * p.j, -m[0]), (3 * p.j + 1, -m[1]), (3 * p.j + 2, -dot(m, [-u[1], u[0]]) / rb), (vw, -p.k * m[0]), (ph, -dot(o, t) / 100.0), (f0, 1.0)], dot(o, m) - self.gap / 2.0, true);
            }
            add(&[(ph, 1.0)], 10.0, false); add(&[(ph, -1.0)], 10.0, false);
        }
        for i in 0..n {
            if self.sym.as_ref().is_some_and(|h| h[i].m.is_some()) { continue; }
            let r = self.sh[self.id[i]].r;
            for v in pose(&self.sh[self.id[i]].hull, s.c[i], s.th[i]) {
                let ux = v[0] - s.c[i][0];
                if let Some((x0, x1)) = self.len {
                    let x1 = if self.sheet { s.w } else { x1 };
                    let uy = v[1] - s.c[i][1];
                    if v[0] < x0 + reach { add(&[(3 * i, -1.0), (3 * i + 2, uy / r)], v[0] - x0, true); }
                    if v[0] > x1 - reach { add(&[(3 * i, 1.0), (3 * i + 2, -uy / r), (vw, if self.sheet { -1.0 } else { 0.0 })], x1 - v[0], true); }
                }
                if v[1] < self.lo + reach { add(&[(3 * i + 1, -1.0), (3 * i + 2, -ux / r)], v[1] - self.lo, true); }
                if v[1] > self.hi - reach { add(&[(3 * i + 1, 1.0), (3 * i + 2, ux / r)], self.hi - v[1], true); }
            }
            for c in 0..3 { let t = if c == 2 && !free { 0.0 } else { tr }; let f = if self.sheet && c == 0 { s.c[i][0] / s.w } else { 0.0 }; add(&[(3 * i + c, 1.0), (vw, -f)], t, false); add(&[(3 * i + c, -1.0), (vw, f)], t, false); }
        }
        let fixed = self.len.is_some() && !self.sheet;
        add(&[(vw, 1.0)], if shrink || fixed { 0.0 } else { 4.0 * tr }, false);
        add(&[(vw, -1.0)], if fixed { 0.0 } else if self.sheet { 20.0 * tr } else { (4.0 * tr).min((s.w - self.inst.min_w as f64).max(0.0)) }, false);
        add(&[(sl, -1.0)], 0.0, false);
        let log = std::env::var("CMPLOG").is_ok_and(|v| v == "3");
        let t1 = Instant::now();
        let nr = if self.sym.is_some() { n / 2 } else { n };
        let mut g = vec![0.0; 3 * nr + 2]; g[3 * nr] = 1.0; g[3 * nr + 1] = if self.len.is_some() { 1000.0 } else { price() }; // long chains of pieces on a whole sheet need the high price
        if let (Some(d), None) = (dir, &self.sym) { for (i, v) in d.iter().enumerate() { g[i] = *v; } }
        let ix = |i: usize| self.sym.as_ref().map_or(i, |h| h[i].r) as u32;
        let lp = crate::lp::Lp { n: nr, pairs: pairs.iter().map(|p| (ix(p.i), ix(p.j))).collect(), rows, q: g };
        sparrow::prof::add(16, tp); let tp = sparrow::prof::now();
        let y = lp.solve((self.o.ltol * tr).clamp(1e-5, if self.sheet { 1.0 } else if self.o.base > 0.0 { 0.1 } else { self.o.ltol }));
        sparrow::prof::add(17, tp);
        let ms = t1.elapsed().as_secs_f32() * 1e3;
        if log { eprintln!("OWN pieces {n} part pairs {} rows {} tr {tr:.2} | build {:.0} solve {ms:.1} ms, {:?}", pairs.len(), lp.rows.len(), (t1 - t0).as_secs_f32() * 1e3, y.as_ref().map(|y| (y.1, y.0[3 * nr], y.0[3 * nr + 1]))); }
        if !old {
            let x = y?.0;
            let at = |i: usize| 3 * ix(i) as usize; // images are set by `mirror`
            let mut t = State {
                c: (0..n).map(|i| [s.c[i][0] + x[at(i)], s.c[i][1] + x[at(i) + 1]]).collect(),
                th: (0..n).map(|i| if free { s.th[i] + x[at(i) + 2] / self.sh[self.id[i]].r } else { s.th[i] }).collect(),
                w: s.w + x[3 * nr],
            };
            self.mirror(&mut t);
            return Some(t);
        }
        let m = b.len();
        let a = CscMatrix::new_from_triplets(m, nv, ri, ci, va);
        let mut q = vec![0.0; nv]; q[vw] = 1.0; q[sl] = 1000.0;
        if let Some(d) = dir { for (i, v) in d.iter().enumerate() { q[i] = *v; } }
        let set = DefaultSettings { verbose: false, max_iter: 60, tol_gap_abs: 1e-5, tol_gap_rel: 1e-5, tol_feas: 1e-7, ..Default::default() };
        let t1 = Instant::now();
        let mut lp = DefaultSolver::new(&CscMatrix::zeros((nv, nv)), &q, &a, &b, &[NonnegativeConeT(m)], set).ok()?;
        let t2 = Instant::now();
        lp.solve();
        if std::env::var("CMPLOG").is_ok_and(|v| v == "3") { eprintln!("LP pieces {n} part pairs {} vars {nv} rows {m} nnz {} tr {tr:.2} | build {:.0} setup {:.0} solve {:.0} ms, {} iterations {:?} w {:.5} slack {:.6}", pairs.len(), a.nzval.len(), (t1 - t0).as_secs_f32() * 1e3, (t2 - t1).as_secs_f32() * 1e3, t2.elapsed().as_secs_f32() * 1e3, lp.solution.iterations, lp.solution.status, lp.solution.x[vw], lp.solution.x[sl]); }
        if !matches!(lp.solution.status, SolverStatus::Solved | SolverStatus::AlmostSolved) { return None; }
        let x = &lp.solution.x;
        Some(State {
            c: (0..n).map(|i| [s.c[i][0] + x[3 * i], s.c[i][1] + x[3 * i + 1]]).collect(),
            th: (0..n).map(|i| if free { s.th[i] + x[3 * i + 2] / self.sh[self.id[i]].r } else { s.th[i] }).collect(),
            w: s.w + x[vw],
        })
    }
}

fn ctx<'a>(inst: &'a Inst, pls: &[crate::inst::Pl], w: f32, len: Option<(f64, f64)>) -> (Ctx<'a>, State) {
    let sh: Vec<Shape> = inst.items.iter().map(|it| {
        let v: Vec<P2> = it.shape_cd().vertices().iter().map(|p| [p.0 as f64, p.1 as f64]).collect();
        { let r = v.iter().map(|p| p[0].hypot(p[1])).fold(1.0, f64::max); Shape::new(v, r) }
    }).collect();
    let h = SEP as f64 / 2.0 + 0.01;
    let s = State { c: pls.iter().map(|p| { let t = p.1.translation(); [t.0 as f64, t.1 as f64] }).collect(), th: pls.iter().map(|p| p.1.rotation() as f64).collect(), w: w as f64 };
    (Ctx { rot: Default::default(), sym: None, o: Opt::default(), inst, id: pls.iter().map(|p| p.0).collect(), sh, lo: h, hi: inst.w - 0.02 - h, len, sheet: false, gap: GAP }, s)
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

/// The outline with concave corners filled in by at most `eps` mm: contains the original, with far fewer convex parts
fn fill_corners(v: &[P2], eps: f64) -> Vec<P2> {
    let n = v.len();
    let mut k: Vec<usize> = (0..n).collect();
    let cost = |a: usize, c: usize| { // depth of the filled corner between the vertices a and c; None when the outline would be cut
        let l = (v[c][0] - v[a][0]).hypot(v[c][1] - v[a][1]);
        let (mut i, mut d) = ((a + 1) % n, 0.0f64);
        while i != c { let h = cross(v[a], v[c], v[i]) / l.max(1e-9); if h < -1e-9 { return None; } d = d.max(h); i = (i + 1) % n; }
        (d <= eps && l > 1e-6).then_some(d)
    };
    while k.len() > 4 {
        let m = k.len();
        let Some((_, i)) = (0..m).filter_map(|i| cost(k[(i + m - 1) % m], k[(i + 1) % m]).map(|d| (d, i))).min_by(|a, b| a.0.total_cmp(&b.0)) else { break };
        k.remove(i);
    }
    k.into_iter().map(|i| v[i]).collect()
}

/// A finished layout of the whole fabric (`len` long, no overlaps) whose pieces and right wall move together
pub struct Sheet<'a> { ctx: Ctx<'a>, /** shapes for the programme (a little larger) while `ctx` has the exact ones */ rough: Vec<Shape>, s: State, ord: Vec<usize>, h: f64, v0: f64, rnd: u64, /** programmes solved */ pub lps: usize, log: bool }
impl<'a> Sheet<'a> {
    /// exact: the original outlines instead of the simplified and inflated collision shapes
    pub fn new(inst: &'a Inst, pls: &[crate::inst::Pl], len: f32, exact: bool, ltol: f64, seed: u64, eps: f64) -> Self {
        let h = SEP as f64 / 2.0 + 0.01;
        let mut ord: Vec<usize> = (0..pls.len()).collect(); // from left to right: neighbours get close numbers, which keeps the equations narrow
        ord.sort_by(|a, b| pls[*a].1.translation().0.total_cmp(&pls[*b].1.translation().0));
        let v: Vec<crate::inst::Pl> = ord.iter().map(|i| pls[*i]).collect();
        let (mut ctx, mut s) = ctx(inst, &v, len - h as f32, Some((h, 0.0)));
        ctx.sheet = true; ctx.o.ltol = ltol;
        if exact {
            let (e, p, g) = (0.0025, crate::inst::PAD, crate::inst::edge()); // a real coordinate is p - g more than one of the search
            ctx.gap = 1.0 + e; ctx.lo = e - p + g; ctx.hi = inst.w - p - e - g; ctx.len = Some((e - p + g, 0.0)); s.w += h - p - e - g;
            ctx.rot = Default::default();
            ctx.sh = inst.items.iter().zip(&inst.pieces).map(|(it, q)| {
                let t = it.shape_orig().pre_transform.translation();
                let mut v: Vec<P2> = q.verts.iter().map(|x| [x[0] + t.0 as f64, x[1] + t.1 as f64]).collect();
                v.dedup_by(|a, b| (a[0] - b[0]).hypot(a[1] - b[1]) < 1e-6);
                if (0..v.len()).map(|i| cross([0.0; 2], v[i], v[(i + 1) % v.len()])).sum::<f64>() < 0.0 { v.reverse(); }
                { let r = v.iter().map(|p| p[0].hypot(p[1])).fold(1.0, f64::max); Shape::new(v, r) }
            }).collect();
        }
        let v0 = ctx.viol(&s);
        let rough: Vec<Shape> = ctx.sh.iter().map(|q| { let v = if eps > 0.0 { fill_corners(&q.hull, eps) } else { q.hull.clone() }; Shape::new(v, q.r) }).collect();
        if std::env::var("CMPLOG").is_ok_and(|v| v == "2") { eprintln!("  SHEET parts {} -> {}, corners {} -> {}", ctx.sh.iter().map(|s| s.parts.len()).sum::<usize>(), rough.iter().map(|s| s.parts.len()).sum::<usize>(), ctx.sh.iter().map(|s| s.hull.len()).sum::<usize>(), rough.iter().map(|s| s.hull.len()).sum::<usize>()); }
        Sheet { rough, h: if exact { crate::inst::PAD + 0.0025 + crate::inst::edge() } else { h }, ctx, s, ord, v0, rnd: seed.wrapping_mul(0x9E3779B97F4A7C15) | 1, lps: 0, log: std::env::var("CMPLOG").is_ok_and(|v| v == "2") }
    }
    pub fn len(&self) -> f32 { (self.s.w + self.h) as f32 }
    fn step(&mut self, s: &State, tr: f64, shrink: bool, dir: Option<&[f64]>) -> Option<State> {
        self.lps += 1;
        std::mem::swap(&mut self.ctx.sh, &mut self.rough);
        let r = self.ctx.step_dir(s, tr, shrink, dir);
        std::mem::swap(&mut self.ctx.sh, &mut self.rough);
        r
    }
    fn ok(&self, v: f64) -> bool { v < self.v0.max(2e-3) + 1e-6 }
    /// Small moves of everything against linearisation errors
    fn fix(&mut self, mut c: State, stop: &dyn Fn() -> bool) -> Option<State> {
        let mut v = self.ctx.viol(&c);
        for _ in 0..3 { if self.ok(v) || stop() { break; } c = self.step(&c, (2.0 * v).max(0.02), false, None)?; v = self.ctx.viol(&c); }
        self.ok(v).then_some(c)
    }
    /// Shorter and shorter until the length is `goal` or the steps bring nothing any more
    pub fn shrink(&mut self, goal: f32, tr0: f64, tr1: f64, stop: &dyn Fn() -> bool) {
        let (t0, w0, mut tr) = (Instant::now(), self.s.w, tr0);
        while tr > tr1 && self.len() > goal && !stop() {
            let s = self.s.clone();
            let c = self.step(&s, tr, true, None).and_then(|c| self.fix(c, stop));
            match c { Some(c) if c.w < self.s.w - 1e-3 => { let g = self.s.w - c.w; if g < tr { tr /= 2.0; } self.s = c; } _ => tr /= 3.0 }
            if self.log { eprintln!("  SHEET {:.2}s tr {tr:.2} shorter by {:.2}, {} programmes", t0.elapsed().as_secs_f32(), w0 - self.s.w, self.lps); }
        }
    }
    /// Pushes all pieces at random by up to `tr` mm at the same length and shortens again; keeps the result when it is not longer
    pub fn jig(&mut self, goal: f32, tr: f64, tr1: f64, stop: &dyn Fn() -> bool) -> bool {
        let mut r = self.rnd;
        let d: Vec<f64> = (0..3 * self.ctx.id.len()).map(|_| { r ^= r << 13; r ^= r >> 7; r ^= r << 17; 0.05 * ((r >> 11) as f64 / (1u64 << 53) as f64 * 2.0 - 1.0) }).collect();
        self.rnd = r;
        let old = self.s.clone();
        let Some(c) = self.step(&old, tr, true, Some(&d)).and_then(|c| self.fix(c, stop)) else { return false };
        self.s = c;
        self.shrink(goal, tr, tr1, stop);
        if self.s.w < old.w - 1e-3 { true } else { self.s = old; false }
    }
    /// The pieces in the order of `pls`
    pub fn layout(&self, pls: &[crate::inst::Pl]) -> Vec<crate::inst::Pl> {
        let mut out = pls.to_vec();
        for (x, i) in self.ord.iter().enumerate() { out[*i].1 = DTransformation::new(self.s.th[x] as f32, (self.s.c[x][0] as f32, self.s.c[x][1] as f32)); }
        out
    }
}

/// Shortens a finished layout of the whole fabric by moving all its pieces and the right wall together. Stops early at `goal`.
/// Returns the pieces in the same order and the new length.
pub fn squeeze_sheet(inst: &Inst, pls: &[crate::inst::Pl], len: f32, goal: f32, tr0: f64, exact: bool, stop: &dyn Fn() -> bool) -> (Vec<crate::inst::Pl>, f32) {
    let mut s = Sheet::new(inst, pls, len, exact, 1e-3, 1, 0.0);
    s.shrink(goal, tr0, 0.03, stop);
    (s.layout(pls), s.len())
}

/// Never returns a longer block than `b`
pub fn compact(inst: &Inst, b: &Block, deadline: Instant) -> Block { compact_with(inst, b, deadline, Opt::default()) }

pub fn compact_with(inst: &Inst, b: &Block, deadline: Instant, o: Opt) -> Block { let t = sparrow::prof::now(); let r = compact_(inst, b, deadline, o); sparrow::prof::add(14, t); r }
fn compact_(inst: &Inst, b: &Block, deadline: Instant, o: Opt) -> Block {
    let (mut ctx, mut s) = ctx(inst, &b.pls, b.w, None);
    ctx.o = o;
    if o.sym && std::env::var("CLARABEL").is_err() { ctx.find_sym(&mut s); }
    let (w0, t0) = (s.w, Instant::now());
    let v0 = ctx.viol(&s);
    let log = std::env::var("CMPLOG").is_ok_and(|v| v == "2");
    let mut rng = o.seed.wrapping_mul(0x9E3779B97F4A7C15) | 1;
    let mut rnd = move || { rng ^= rng << 13; rng ^= rng >> 7; rng ^= rng << 17; (rng >> 11) as f64 / (1u64 << 53) as f64 * 2.0 - 1.0 };
    let fix = |mut c: State| { // repair linearisation errors with small moves of everything
        let mut v = ctx.viol(&c);
        for _ in 0..3 {
            if v < 2e-3 { break; }
            let Some(c2) = ctx.step(&c, (2.0 * v).max(0.02), false) else { break };
            c = c2; v = ctx.viol(&c);
        }
        (v < 2e-3).then_some(c)
    };
    let shrink = |s: &mut State, tr0: f64, tr1: f64| {
        let mut tr = tr0;
        let mut clean = s.clone();
        while Instant::now() < deadline && tr > tr1 {
            if log { eprintln!("  STEP {:.2}s tr {tr:.3} dens {:.3}", t0.elapsed().as_secs_f32(), b.density(inst) * 100.0 * w0 / s.w); }
            // small linearisation errors may stay for now: the next step takes them into account
            let (w1, tr1_) = (s.w, tr);
            match ctx.step(s, tr, true).and_then(|c| if o.lazy > 0.0 && ctx.viol(&c) < o.lazy * tr { Some(c) } else { fix(c) }) {
                Some(c) if c.w < s.w - 1e-4 => {
                    let gain = s.w - c.w;
                    if gain < 0.1 * tr { tr /= 2.0; } *s = c;
                    if o.lazy == 0.0 || ctx.viol(s) < 2e-3 { clean = s.clone(); }
                    if s.w - 3.0 * gain > o.goal { break; } // the gains shrink from step to step
                }
                _ => tr /= 3.0,
            }
            // back at the block the try began with, or a worse one: no polishing. A failed first step may only have been too long
            if s.w > o.base * (1.0 - 2e-5) && o.base > 0.0 && w1 - s.w < 3e-5 * s.w && (s.w < w1 || tr1_ < tr0) { break; }
        }
        if o.lazy > 0.0 && s.w < clean.w { *s = fix(s.clone()).filter(|c| c.w < clean.w).unwrap_or(clean); }
    };
    if o.deep > 0.0 && v0 > 0.02 {
        let (mut v, mut tr, mut it) = (v0, 6.0f64, 0);
        if v0 > o.deep { return b.clone(); }
        while v >= 2e-3 && it < 8 && tr > 0.02 {
            it += 1;
            let Some(c) = ctx.step(&s, tr, false) else { tr /= 3.0; continue };
            let nv = ctx.viol(&c);
            if nv < v * 0.9 { s = c; v = nv; if v < tr / 4.0 { tr = (v * 2.0).max(0.02); } } else { tr /= 2.5; }
        }
        if v >= 2e-3 || s.w > w0 * 1.03 { return b.clone(); }
    }
    shrink(&mut s, o.tr0, if o.jig > 0 { 0.2 } else { o.tr1 });
    for r in 0..o.jig {
        if Instant::now() >= deadline { break; }
        // random push at (nearly) constant length, then shorten again; keep only improvements
        let d: Vec<f64> = (0..3 * ctx.id.len()).map(|_| 0.05 * rnd()).collect();
        let tr = [4.0, 2.0, 8.0][r % 3];
        let Some(mut c) = ctx.step_dir(&s, tr, true, Some(&d)).and_then(&fix) else { continue };
        shrink(&mut c, 4.0, 0.2);
        if c.w < s.w + 1e-3 { s = c; }
    }
    if o.jig > 0 { shrink(&mut s, 0.2, 0.004); }
    if std::env::var("CMPLOG").is_ok() { eprintln!("COMPACT sym {} k{} parts {} start viol {v0:.4} density {:.3} -> {:.3} in {:.2}s", ctx.sym.is_some(), b.k, ctx.id.iter().map(|i| ctx.sh[*i].parts.len()).sum::<usize>(), b.density(inst) * 100.0, b.density(inst) * 100.0 * w0 / s.w, t0.elapsed().as_secs_f32()); }
    if s.w >= w0 - 1e-4 && o.deep == 0.0 { return b.clone(); }
    let w = s.w as f32;
    Block { k: b.k, w, pls: ctx.id.iter().enumerate().map(|(x, i)| (*i, DTransformation::new(s.th[x] as f32, ((s.c[x][0] as f32).rem_euclid(w), s.c[x][1] as f32)))).collect() }
}

/// Every piece has a partner under a half turn of the block
pub fn is_sym(inst: &Inst, b: &Block) -> bool { let (mut c, mut s) = ctx(inst, &b.pls, b.w, None); c.find_sym(&mut s) }
