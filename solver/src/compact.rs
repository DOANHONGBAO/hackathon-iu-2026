//! Simultaneous compaction of a periodic block: all pieces and the period move together (after Li & Milenkovic 1995, extended with
//! rotation). Sequential LP; every pair of nearby convex parts keeps a separating line whose angle and offset are variables too.
use crate::block::Block;
use crate::fix::{self, Pose, Tab};
use crate::inst::{Inst, SEP};
use clarabel::algebra::CscMatrix;
use clarabel::solver::{DefaultSettings, DefaultSolver, IPSolver, SolverStatus, SupportedConeT::NonnegativeConeT};
use jagua_rs::Instant;
use jagua_rs::geometry::DTransformation;

type P2 = [f64; 2];
/// The collision shapes already contain the required gap; this only absorbs f32 rounding
const GAP: f64 = 0.01;

fn cross(o: P2, a: P2, b: P2) -> f64 { (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]) }
pub fn dot(a: P2, b: P2) -> f64 { a[0] * b[0] + a[1] * b[1] }

/// Convex parts of a simple polygon: ear clipping, then greedy removal of unnecessary diagonals
pub fn convex_parts(v: &[P2]) -> Vec<Vec<P2>> {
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

pub fn convex_hull(v: &[P2]) -> Vec<P2> {
    let mut p = v.to_vec();
    p.sort_by(|a, b| a[0].total_cmp(&b[0]).then(a[1].total_cmp(&b[1])));
    let half = |it: &mut dyn Iterator<Item = &P2>| { let mut h: Vec<P2> = vec![]; for &q in it { while h.len() > 1 && cross(h[h.len() - 2], h[h.len() - 1], q) <= 1e-9 { h.pop(); } h.push(q); } h.pop(); h };
    let mut a = half(&mut p.iter()); a.extend(half(&mut p.iter().rev())); a
}

/// Distance of two convex polygons (negative: penetration), unit normal from a to b and a point between them
pub fn sep(a: &[P2], b: &[P2]) -> (f64, P2, P2) {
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

/// Outline, its convex hull and convex parts, largest distance from the centre
pub struct Shape { pub conv: Vec<P2>, pub hull: Vec<P2>, pub parts: Vec<Vec<P2>>, pub r: f64 }
#[derive(Clone)]
struct State { c: Vec<P2>, th: Vec<f64>, w: f64 }
struct Pair { i: usize, j: usize, k: f64, a: Vec<P2>, b: Vec<P2>, d: f64, n: P2, o: P2 }

/// `len`: Some(x limits) for the finite fabric, None for a periodic block
/// rf: pairs within rf * trust region + 1 mm are considered; tr0: first trust region; jig: rounds of random pushes at fixed length; seed
#[derive(Clone, Copy)]
pub struct Opt { pub rf: f64, pub tr0: f64, pub jig: usize, pub seed: u64, /* give up when the period will clearly stay above this */ pub goal: f64, /* last trust region */ pub tr1: f64, /* first remove overlaps up to this depth (mm); the period may grow */ pub deep: f64, /* keep a 180-degree symmetric block symmetric: half of the variables */ pub sym: bool, /* overlaps below this share of the trust region are repaired by the next step */ pub lazy: f64, /* accuracy of one step relative to the trust region */ pub ltol: f64 }
impl Default for Opt { fn default() -> Self { Opt { rf: 1.5, tr0: 8.0, jig: 0, seed: 1, goal: f64::MAX, tr1: 0.004, deep: 0.0, sym: false, lazy: 0.0, ltol: 1e-3 } } }
/// Piece x of a 180-degree symmetric block: representative number `r` itself (`m` None) or its image at (m * w - x, H - y)
#[derive(Clone, Copy)]
struct Half { r: usize, of: usize, m: Option<f64> }
struct Ctx<'a> { sym: Option<Vec<Half>>, o: Opt, inst: &'a Inst, id: Vec<usize>, sh: &'a [Shape], /* every piece keeps its angle of 0 or 180 degrees: +1 or -1 */ fix: Option<(&'a Tab, Vec<f64>)>, lo: f64, hi: f64, len: Option<(f64, f64)>, /* the right wall is at State::w and moves; every piece follows it in proportion to its x */ sheet: bool, /* smallest distance of two shapes */ gap: f64 }

pub fn pose(v: &[P2], c: P2, th: f64) -> Vec<P2> { let (s, k) = th.sin_cos(); v.iter().map(|p| [p[0] * k - p[1] * s + c[0], p[0] * s + p[1] * k + c[1]]).collect() }
pub fn bbox(v: &[P2]) -> [f64; 4] { v.iter().fold([f64::MAX, f64::MAX, f64::MIN, f64::MIN], |b, p| [b[0].min(p[0]), b[1].min(p[1]), b[2].max(p[0]), b[3].max(p[1])]) }
pub fn far(a: &[f64; 4], b: &[f64; 4], dx: f64, r: f64) -> bool { a[0] > b[2] + dx + r || b[0] + dx > a[2] + r || a[1] > b[3] + r || b[1] > a[3] + r }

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
        if let Some(v) = &self.sym { for (i, p) in v.iter().enumerate() { if let Some(m) = p.m { s.c[i] = [m * s.w - s.c[p.of][0], self.lo + self.hi - s.c[p.of][1]]; let t = s.th[p.of]; s.th[i] = if t > 0.0 { t - std::f64::consts::PI } else { t + std::f64::consts::PI }; } } }
    }
    fn pairs(&self, s: &State, reach: f64) -> Vec<Pair> {
        let t = sparrow::prof::now(); let r = self.pairs_(s, reach); sparrow::prof::add(15, t); r
    }
    fn pairs_(&self, s: &State, reach: f64) -> Vec<Pair> {
        let n = self.id.len();
        let q: Vec<Vec<(Vec<P2>, [f64; 4])>> = (0..n).map(|i| self.sh[self.id[i]].parts.iter().map(|p| { let v = pose(p, s.c[i], s.th[i]); let b = bbox(&v); (v, b) }).collect()).collect();
        let bb: Vec<[f64; 4]> = q.iter().map(|p| p.iter().fold([f64::MAX, f64::MAX, f64::MIN, f64::MIN], |b, (_, x)| [b[0].min(x[0]), b[1].min(x[1]), b[2].max(x[2]), b[3].max(x[3])])).collect();
        let mut out = vec![];
        for i in 0..n { for j in i..n {
            let k0 = ((bb[i][0] - reach - bb[j][2]) / s.w).ceil() as i64;
            let k1 = ((bb[i][2] + reach - bb[j][0]) / s.w).floor() as i64;
            let (k0, k1) = if self.len.is_some() { if i == j { continue } else { (0, 0) } } else { (k0, k1) };
            if let Some(v) = &self.sym { // the image of this pair is the same constraint
                let (a, b) = (v[i], v[j]);
                if (if a.r <= b.r { a.m } else { b.m }).is_some() && (a.r != b.r || i == j) { continue; }
            }
            for k in k0..=k1 {
                if i == j && k <= 0 { continue; }
                let dx = k as f64 * s.w;
                if far(&bb[i], &bb[j], dx, reach) { continue; }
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
    /// Pairs of convex parts within `reach` when all angles are fixed: pieces i and j, period images between them, distance, normal from i to j
    fn near(&self, (tab, sg): &(&Tab, Vec<f64>), s: &State, reach: f64, f: &mut impl FnMut(usize, usize, f64, f64, P2)) {
        let t = sparrow::prof::now();
        let ps: Vec<Pose> = self.id.iter().enumerate().map(|(x, i)| (*i, s.c[x], sg[x])).collect();
        let bb: Vec<[f64; 4]> = ps.iter().map(|p| tab.bbox(p)).collect();
        for i in 0..ps.len() { for j in i..ps.len() {
            let (k0, k1) = if self.len.is_some() { if i == j { continue } else { (0, 0) } } else { (((bb[i][0] - reach - bb[j][2]) / s.w).ceil() as i64, ((bb[i][2] + reach - bb[j][0]) / s.w).floor() as i64) };
            if let Some(v) = &self.sym { // the image of this pair is the same constraint
                let (a, b) = (v[i], v[j]);
                if (if a.r <= b.r { a.m } else { b.m }).is_some() && (a.r != b.r || i == j) { continue; }
            }
            for k in k0..=k1 {
                let dx = k as f64 * s.w;
                if (i == j && k <= 0) || far(&bb[i], &bb[j], dx, reach) { continue; }
                let q = (ps[j].0, [ps[j].1[0] + dx, ps[j].1[1]], ps[j].2);
                tab.near(&ps[i], &q, reach, f64::MAX, &mut |d, n| f(i, j, k as f64, d, n));
            }
        } }
        sparrow::prof::add(15, t);
    }
    fn viol(&self, s: &State) -> f64 {
        if let Some(fx) = &self.fix {
            let mut v = f64::MIN;
            self.near(fx, s, self.gap + 0.5, &mut |_, _, _, d, _| v = v.max(self.gap - d));
            return (0..self.id.len()).map(|i| { let b = fx.0.bbox(&(self.id[i], s.c[i], fx.1[i])); (self.lo - b[1]).max(b[3] - self.hi).max(self.len.map_or(f64::MIN, |l| (l.0 - b[0]).max(b[2] - if self.sheet { s.w } else { l.1 }))) }).fold(v.max(0.0), f64::max);
        }
        let p = self.pairs(s, self.gap + 0.5).iter().map(|p| self.gap - p.d).fold(0.0, f64::max);
        (0..self.id.len()).map(|i| { let b = bbox(&pose(&self.sh[self.id[i]].hull, s.c[i], s.th[i])); (self.lo - b[1]).max(b[3] - self.hi).max(self.len.map_or(f64::MIN, |l| (l.0 - b[0]).max(b[2] - if self.sheet { s.w } else { l.1 }))) }).fold(p, f64::max)
    }
    /// One LP step inside a trust region of `tr` mm
    fn step(&self, s: &State, tr: f64, shrink: bool) -> Option<State> { self.step_dir(s, tr, shrink, None) }
    /// `step_dir` for fixed angles: the same optimum from two variables per piece and one row per pair of parts
    fn step_fix(&self, fx: &(&Tab, Vec<f64>), s: &State, tr: f64, shrink: bool, dir: Option<&[f64]>) -> Option<State> {
        let n = self.id.len();
        let nr = if self.sym.is_some() { n / 2 } else { n };
        let (mut lp, ix) = self.lp_fix(fx, s, tr, shrink);
        if let (Some(d), None) = (dir, &self.sym) { for i in 0..n { for c in 0..2 { lp.q[2 * ix[i] as usize + c] = d[3 * i + c]; } } }
        let t = sparrow::prof::now();
        let y = lp.solve((self.o.ltol * tr).clamp(1e-5, self.o.ltol));
        sparrow::prof::add(16, t);
        if std::env::var("CMPLOG").is_ok_and(|v| v == "3") { eprintln!("FIX pieces {n} rows {} tr {tr:.2} | {:?}", lp.rows.len(), y.as_ref().map(|y| (y.1, y.0[2 * nr], y.0[2 * nr + 1]))); }
        let x = y?.0;
        let mut t = State { c: (0..n).map(|i| { let k = 2 * ix[i] as usize; [s.c[i][0] + x[k], s.c[i][1] + x[k + 1]] }).collect(), th: s.th.clone(), w: s.w + x[2 * nr] };
        self.mirror(&mut t);
        Some(t)
    }
    /// The programme of `step_fix` and the number of every piece in it
    fn lp_fix(&self, fx: &(&Tab, Vec<f64>), s: &State, tr: f64, shrink: bool) -> (fix::Lp, Vec<u32>) {
        let n = self.id.len();
        let reach = self.o.rf * tr + 1.0 + self.gap;
        let nr = if self.sym.is_some() { n / 2 } else { n };
        // neighbours get close numbers: from left to right; a symmetric block repeats itself mirrored, so it is folded first
        let at = |i: usize| match &self.sym { Some(_) => { let x = s.c[i][0].rem_euclid(s.w); x.min(s.w - x) } None => s.c[i][0] };
        let mut ord: Vec<usize> = (0..n).filter(|i| self.sym.as_ref().is_none_or(|h| h[*i].m.is_none())).collect();
        ord.sort_by(|a, b| at(*a).total_cmp(&at(*b)));
        let mut ix = vec![0u32; n];
        for (x, i) in ord.iter().enumerate() { ix[*i] = x as u32; }
        if let Some(h) = &self.sym { for i in 0..n { ix[i] = ix[h[i].of]; } }
        // an image moves opposite to its representative, plus the change of the periods between them
        let img = |i: usize, g: P2| match self.sym.as_ref().and_then(|h| h[i].m) { Some(m) => ([-g[0], -g[1]], m * g[0]), None => (g, 0.0) };
        let mut lp = fix::Lp::new(nr, 24 * n);
        self.near(fx, s, reach, &mut |i, j, k, d, m| {
            let ((g, u), (h, v)) = (img(i, m), img(j, [-m[0], -m[1]]));
            lp.add(ix[i], g, ix[j], h, u + v - k * m[0], -2.0, d - self.gap);
        });
        for &i in &ord {
            let (x, b) = (ix[i], fx.0.bbox(&(self.id[i], s.c[i], fx.1[i])));
            if let Some((x0, x1)) = self.len {
                let x1 = if self.sheet { s.w } else { x1 };
                if b[0] < x0 + reach { lp.one(x, [-1.0, 0.0], 0.0, -1.0, b[0] - x0); }
                if b[2] > x1 - reach { lp.one(x, [1.0, 0.0], if self.sheet { -1.0 } else { 0.0 }, -1.0, x1 - b[2]); }
            }
            if b[1] < self.lo + reach { lp.one(x, [0.0, -1.0], 0.0, -1.0, b[1] - self.lo); }
            if b[3] > self.hi - reach { lp.one(x, [0.0, 1.0], 0.0, -1.0, self.hi - b[3]); }
            let f = if self.sheet { s.c[i][0] / s.w } else { 0.0 };
            lp.one(x, [1.0, 0.0], -f, 0.0, tr); lp.one(x, [-1.0, 0.0], f, 0.0, tr);
            lp.one(x, [0.0, 1.0], 0.0, 0.0, tr); lp.one(x, [0.0, -1.0], 0.0, 0.0, tr);
        }
        let fixed = self.len.is_some() && !self.sheet;
        lp.one(crate::lp::NONE, [0.0; 2], 1.0, 0.0, if shrink || fixed { 0.0 } else { 4.0 * tr });
        lp.one(crate::lp::NONE, [0.0; 2], -1.0, 0.0, if fixed { 0.0 } else if self.sheet { 20.0 * tr } else { (4.0 * tr).min((s.w - self.inst.min_w as f64).max(0.0)) });
        lp.one(crate::lp::NONE, [0.0; 2], 0.0, -1.0, 0.0);
        (lp, ix)
    }
    /// `dir`: push every piece in the given direction (x, y, turn) instead of only shortening the period
    fn step_dir(&self, s: &State, tr: f64, shrink: bool, dir: Option<&[f64]>) -> Option<State> {
        if let Some(fx) = &self.fix { return self.step_fix(fx, s, tr, shrink, dir); }
        let n = self.id.len();
        let t0 = Instant::now();
        let reach = self.o.rf * tr + 1.0 + self.gap;
        let pairs = self.pairs(s, reach);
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
            let ha = p.a.iter().map(|v| dot(*v, m)).fold(f64::MIN, f64::max);
            let hb = p.b.iter().map(|v| dot(*v, m)).fold(f64::MAX, f64::min);
            let (ra, rb) = (self.sh[self.id[p.i]].r, self.sh[self.id[p.j]].r);
            for v in p.a.iter().filter(|v| dot(**v, m) > ha - reach) {
                let u = [v[0] - s.c[p.i][0], v[1] - s.c[p.i][1]]; let o = [v[0] - p.o[0], v[1] - p.o[1]];
                add(&[(3 * p.i, m[0]), (3 * p.i + 1, m[1]), (3 * p.i + 2, dot(m, [-u[1], u[0]]) / ra), (ph, dot(o, t) / 100.0), (f0, -1.0)], -self.gap / 2.0 - dot(o, m), true);
            }
            for v in p.b.iter().filter(|v| dot(**v, m) < hb + reach) {
                let u = [v[0] - p.k * s.w - s.c[p.j][0], v[1] - s.c[p.j][1]]; let o = [v[0] - p.o[0], v[1] - p.o[1]];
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
        let mut g = vec![0.0; 3 * nr + 2]; g[3 * nr] = 1.0; g[3 * nr + 1] = 1000.0;
        if let (Some(d), None) = (dir, &self.sym) { for (i, v) in d.iter().enumerate() { g[i] = *v; } }
        let ix = |i: usize| self.sym.as_ref().map_or(i, |h| h[i].r) as u32;
        let lp = crate::lp::Lp { n: nr, pairs: pairs.iter().map(|p| (ix(p.i), ix(p.j))).collect(), rows, q: g };
        let t = sparrow::prof::now();
        let y = lp.solve((self.o.ltol * tr).clamp(1e-5, self.o.ltol));
        sparrow::prof::add(16, t);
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

/// Whether each piece is turned (-1) or not (+1) when the rules allow only 0 and 180 degrees; None: use the general programme (always with FIXLP=0)
pub fn fixed(inst: &Inst, pls: &[crate::inst::Pl]) -> Option<Vec<f64>> {
    static OFF: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    if inst.rots.is_empty() || *OFF.get_or_init(|| std::env::var("FIXLP").is_ok_and(|v| v == "0")) { return None; }
    pls.iter().map(|p| fix::sign(p.1.rotation() as f64)).collect()
}

fn ctx<'a>(inst: &'a Inst, pls: &[crate::inst::Pl], w: f32, len: Option<(f64, f64)>) -> (Ctx<'a>, State) {
    let h = SEP as f64 / 2.0 + 0.01;
    let s = State { c: pls.iter().map(|p| { let t = p.1.translation(); [t.0 as f64, t.1 as f64] }).collect(), th: pls.iter().map(|p| p.1.rotation() as f64).collect(), w: w as f64 };
    (Ctx { sym: None, o: Opt::default(), inst, id: pls.iter().map(|p| p.0).collect(), sh: &inst.tab(false).sh, fix: fixed(inst, pls).map(|g| (inst.tab(false), g)), lo: h, hi: inst.w - 0.02 - h, len, sheet: false, gap: GAP }, s)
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

/// Shortens a finished layout of the whole fabric (`len` long, no overlaps) by moving all its pieces and the right wall together.
/// Stops early at `goal`. Returns the pieces in the same order and the new length.
pub fn squeeze_sheet(inst: &Inst, pls: &[crate::inst::Pl], len: f32, goal: f32, tr0: f64, exact: bool, stop: &dyn Fn() -> bool) -> (Vec<crate::inst::Pl>, f32) {
    let h = SEP as f64 / 2.0 + 0.01;
    let mut ord: Vec<usize> = (0..pls.len()).collect(); // from left to right: neighbours get close numbers, which keeps the equations narrow
    ord.sort_by(|a, b| pls[*a].1.translation().0.total_cmp(&pls[*b].1.translation().0));
    let v: Vec<crate::inst::Pl> = ord.iter().map(|i| pls[*i]).collect();
    let (mut ctx, mut s) = ctx(inst, &v, len - h as f32, Some((h, 0.0)));
    ctx.sheet = true;
    // the original outlines instead of the simplified and inflated collision shapes: about 0.01 mm to spare instead of a multiple of it
    if exact {
        let (e, p) = (0.0025, crate::inst::PAD);
        ctx.gap = 1.0 + e; ctx.lo = e - p; ctx.hi = inst.w - p - e; ctx.len = Some((e - p, 0.0)); s.w += h - p - e;
        ctx.sh = &inst.tab(true).sh;
        if let Some(f) = &mut ctx.fix { f.0 = inst.tab(true); }
    }
    let h = if exact { crate::inst::PAD + 0.0025 } else { h };
    let (t0, w0, v0) = (Instant::now(), s.w, ctx.viol(&s));
    let (mut tr, mut it) = (tr0, 0);
    let ok = |v: f64| v < v0.max(2e-3) + 1e-6;
    while tr > 0.03 && s.w + h > goal as f64 && !stop() {
        it += 1;
        let c = ctx.step(&s, tr, true).and_then(|mut c| {
            let mut v = ctx.viol(&c);
            for _ in 0..3 { if ok(v) || stop() { break; } c = ctx.step(&c, (2.0 * v).max(0.02), false)?; v = ctx.viol(&c); }
            ok(v).then_some(c)
        });
        match c { Some(c) if c.w < s.w - 1e-3 => { let g = s.w - c.w; if g < tr { tr /= 2.0; } s = c; } _ => tr /= 3.0 }
        if std::env::var("CMPLOG").is_ok() { eprintln!("  SHEET {:.1}s step {it} tr {tr:.2} shorter by {:.2}", t0.elapsed().as_secs_f32(), w0 - s.w); }
    }
    let mut out = pls.to_vec();
    for (x, i) in ord.iter().enumerate() { out[*i].1 = DTransformation::new(s.th[x] as f32, (s.c[x][0] as f32, s.c[x][1] as f32)); }
    (out, (s.w + h) as f32)
}

/// Never returns a longer block than `b`
pub fn compact(inst: &Inst, b: &Block, deadline: Instant) -> Block { compact_with(inst, b, deadline, Opt::default()) }

pub fn compact_with(inst: &Inst, b: &Block, deadline: Instant, o: Opt) -> Block {
    let t = sparrow::prof::now(); let r = compact_(inst, b, deadline, o); sparrow::prof::add(14, t); r
}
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
            match ctx.step(s, tr, true).and_then(|c| if o.lazy > 0.0 && ctx.viol(&c) < o.lazy * tr { Some(c) } else { fix(c) }) {
                Some(c) if c.w < s.w - 1e-4 => {
                    let gain = s.w - c.w;
                    if gain < 0.1 * tr { tr /= 2.0; } *s = c;
                    if o.lazy == 0.0 || ctx.viol(s) < 2e-3 { clean = s.clone(); }
                    if s.w - 3.0 * gain > o.goal { break; } // the gains shrink from step to step
                }
                _ => tr /= 3.0,
            }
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

/// How much of the force that keeps the period of a compacted block from shrinking goes through each piece (0 = none); the image of a piece in a
/// symmetric block gets the same value. The period cannot shrink as long as the pieces with force stay. None when the pieces turn freely.
pub fn forces(inst: &Inst, b: &Block, sym: bool) -> Option<Vec<f64>> {
    let (mut ctx, mut s) = ctx(inst, &b.pls, b.w, None);
    if sym { ctx.find_sym(&mut s); }
    let (lp, ix) = ctx.lp_fix(ctx.fix.as_ref()?, &s, 0.5, true);
    let f = lp.load(&lp.solve_dual(1e-4)?.2);
    Some(ix.iter().map(|i| f[*i as usize]).collect())
}

/// Deepest overlap (mm) in a block
#[cfg(test)]
pub fn overlap(inst: &Inst, b: &Block) -> f64 { let (c, s) = ctx(inst, &b.pls, b.w, None); c.viol(&s) }

/// Every piece has a partner under a half turn of the block
pub fn is_sym(inst: &Inst, b: &Block) -> bool { let (mut c, mut s) = ctx(inst, &b.pls, b.w, None); c.find_sym(&mut s) }

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fix::tests::{inst, layout};
    use rand::{SeedableRng, rngs::SmallRng};
    /// The programme for fixed angles has the same optimum as the general one, and its steps leave no new overlaps
    #[test]
    fn fixed_angles() {
        let mut n = 0;
        for (file, seed) in [("real100/real_000.json", 1), ("real100/real_001.json", 2), ("stress/concave.json", 3)] {
            let t = inst(file);
            let mut rng = SmallRng::seed_from_u64(seed);
            for (case, jit) in [(0, 3.0), (1, 3.0), (2, 3.0), (3, 3.0), (0, 0.4), (1, 0.4), (2, 0.4), (3, 0.4)] {
                let (mut p, w) = layout(&t, &mut rng, jit);
                let (mut c, mut s) = match case {
                    0 | 1 => { // periodic block, plain or symmetric (every piece with its image)
                        let w = if case == 1 { 2.0 * w } else { w };
                        if case == 1 { let h = t.w - 0.02; for i in 0..p.len() { let (x, y) = p[i].1.translation(); p.push((p[i].0, DTransformation::new(if p[i].1.rotation() > 1.0 { 0.0 } else { std::f32::consts::PI }, ((2.0 * w) as f32 - x, h as f32 - y)))); } }
                        ctx(&t, &p, w as f32, None)
                    }
                    _ => ctx(&t, &p, w as f32, Some((SEP as f64 / 2.0 + 0.01, w))),
                };
                if case == 1 { assert!(c.find_sym(&mut s)); }
                c.sheet = case == 3;
                c.o.rf = 6.0; // far enough that no pair of parts is missed
                assert!(c.fix.is_some());
                for (tr, shrink) in [(8.0, true); 30].into_iter().chain([(2.0, false), (2.0, true), (0.5, true), (0.1, true)]) {
                    let (v, a) = (c.viol(&s), c.step(&s, tr, shrink).unwrap());
                    let va = c.viol(&a);
                    let f = c.fix.take();
                    let (u, b) = (c.viol(&s), c.step(&s, tr, shrink).unwrap());
                    let vb = c.viol(&b);
                    c.fix = f;
                    assert!((u - v).abs() < 1e-3 || u.max(v) < 1e-3, "{file} case {case} overlap {u} {v}");
                    // both minimise the length + 1000 x half of the overlap that is left; without the turning lines the result can only be cleaner
                    assert!(va < vb + 0.02 && (vb > 0.02 || (a.w - b.w).abs() < 0.02), "{file} case {case} tr {tr}: overlap {v:.3} -> {va:.4} / {vb:.4}, length {:.3} -> {:.3} / {:.3}", s.w, a.w, b.w);
                    s = a; n += 1;
                }
            }
        }
        assert_eq!(n, 24 * 34);
    }
}
