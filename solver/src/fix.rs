//! Compaction when every piece keeps its angle and all angles are 0 or 180 degrees.
//! With fixed angles the separating line of two convex parts needs no variables: the parts stay apart as long as their distance along the line's
//! normal does, which is one row per pair of parts over the moves of the two pieces, with the same optimum as the general programme in `lp.rs`.
//! The distance itself is that of a point (the offset of the two pieces) to a convex polygon which depends on the two piece types and on
//! whether one of them is turned, so these polygons (no-fit polygons of the parts) are computed once.
use crate::compact::{Shape, convex_hull, convex_parts};
use crate::lp::{NONE, cholesky, cholesky_band, dot, max_step};
use std::sync::OnceLock;

type P2 = [f64; 2];

/// Edge of a no-fit polygon: outward unit normal, offset, first corner, length
struct Edge { n: P2, c: f64, v: P2, l: f64 }
/// No-fit polygons of all pairs of parts of two pieces: box and edges of each, and the box around all of them
pub struct Nfp { bb: Vec<[f64; 4]>, at: Vec<u32>, e: Vec<Edge>, all: [f64; 4] }

/// Outlines of the piece types and the no-fit polygons, which are made when a pair of types meets for the first time
pub struct Tab { pub sh: Vec<Shape>, /** box of each outline */ bb: Vec<[f64; 4]>, parts: Vec<OnceLock<Nfp>>, hulls: Vec<OnceLock<Nfp>> }

/// +1 for 0 degrees, -1 for 180 degrees, None for any other angle (radians)
pub fn sign(a: f64) -> Option<f64> { let (s, c) = a.sin_cos(); (s.abs() < 1e-5).then_some(c.signum()) }

fn out(b: &[f64; 4], p: P2, r: f64) -> bool { p[0] < b[0] - r || p[1] < b[1] - r || p[0] > b[2] + r || p[1] > b[3] + r }

impl Nfp {
    /// Positions of b (turned by 180 degrees when `r` is -1) relative to a at which they overlap: a - r * b for every part of a and of b
    fn new(a: &[Vec<P2>], b: &[Vec<P2>], r: f64) -> Nfp {
        let mut o = Nfp { bb: vec![], at: vec![0], e: vec![], all: [f64::MAX, f64::MAX, f64::MIN, f64::MIN] };
        for p in a { for q in b {
            let q: Vec<P2> = q.iter().map(|v| [-r * v[0], -r * v[1]]).collect();
            let low = |v: &[P2]| v.iter().copied().min_by(|s, t| s[1].total_cmp(&t[1]).then(s[0].total_cmp(&t[0]))).unwrap();
            let sup = |v: &[P2], n: P2| v.iter().map(|x| x[0] * n[0] + x[1] * n[1]).fold(f64::MIN, f64::max);
            let mut e: Vec<(f64, P2)> = [p, &q].iter().flat_map(|v| (0..v.len()).map(|i| { let (s, t) = (v[i], v[(i + 1) % v.len()]); [t[0] - s[0], t[1] - s[1]] })).filter(|d| d[0].hypot(d[1]) > 1e-9)
                .map(|d| (d[1].atan2(d[0]).rem_euclid(std::f64::consts::TAU), d)).collect();
            e.sort_by(|x, y| x.0.total_cmp(&y.0)); // counterclockwise from the lowest corner
            let (s, t) = (low(p), low(&q));
            let mut v = [s[0] + t[0], s[1] + t[1]];
            let mut bb = [f64::MAX, f64::MAX, f64::MIN, f64::MIN];
            for (_, d) in e {
                let l = d[0].hypot(d[1]); let n = [d[1] / l, -d[0] / l];
                o.e.push(Edge { n, c: sup(p, n) + sup(&q, n), v, l });
                bb = [bb[0].min(v[0]), bb[1].min(v[1]), bb[2].max(v[0]), bb[3].max(v[1])];
                v = [v[0] + d[0], v[1] + d[1]];
            }
            o.all = [o.all[0].min(bb[0]), o.all[1].min(bb[1]), o.all[2].max(bb[2]), o.all[3].max(bb[3])];
            o.bb.push(bb); o.at.push(o.e.len() as u32);
        } }
        o
    }
    /// Distance of point p to polygon k (negative: depth inside) and the unit normal that leads away from it; None beyond `reach`
    fn dist(&self, k: usize, p: P2, reach: f64) -> Option<(f64, P2)> {
        if out(&self.bb[k], p, reach) { return None; }
        let e = &self.e[self.at[k] as usize..self.at[k + 1] as usize];
        let mut best = (f64::MIN, [1.0, 0.0]);
        for x in e { let g = x.n[0] * p[0] + x.n[1] * p[1] - x.c; if g > best.0 { best = (g, x.n); } }
        if best.0 > reach { return None; }
        if best.0 <= 0.0 { return Some(best); }
        let mut d = (f64::MAX, [0.0; 2]);
        for x in e {
            if x.n[0] * p[0] + x.n[1] * p[1] - x.c <= 0.0 { continue; } // the nearest edge faces the point
            let u = (-x.n[1] * (p[0] - x.v[0]) + x.n[0] * (p[1] - x.v[1])).clamp(0.0, x.l);
            let r = [p[0] - x.v[0] + u * x.n[1], p[1] - x.v[1] - u * x.n[0]];
            let l = r[0].hypot(r[1]);
            if l < d.0 { d = (l, r); }
        }
        if d.0 < 1e-6 { return Some(best); }
        (d.0 <= reach).then(|| (d.0, [d.1[0] / d.0, d.1[1] / d.0]))
    }
}

/// Overlap and loss of all pairs of piece types for the search (`sparrow::eval::nfp`), when only 0 and 180 degrees are allowed (never with NFP=0)
#[cfg(feature = "simd")]
pub fn tables(inst: &crate::inst::Inst) -> Option<sparrow::eval::nfp::Tables> {
    use sparrow::eval::nfp::{Poly, Tables};
    if inst.rots.is_empty() || inst.rots.iter().any(|a| sign((*a as f64).to_radians()).is_none()) || std::env::var("NFP").is_ok_and(|v| v == "0") { return None; }
    let tab = inst.tab(false);
    // the convex parts must cover each outline exactly
    let area = |v: &[P2]| (0..v.len()).map(|i| { let (a, b) = (v[i], v[(i + 1) % v.len()]); a[0] * b[1] - a[1] * b[0] }).sum::<f64>() / 2.0;
    if tab.sh.iter().any(|s| { let a = area(&s.hull).abs(); (s.parts.iter().map(|p| area(p)).sum::<f64>() - a).abs() > 1e-6 * a || s.parts.iter().any(|p| area(p) < -1e-6 * a) }) { return None; }
    let shapes: Vec<_> = inst.items.iter().map(|i| i.shape_cd().as_ref()).collect();
    let cells = std::env::var("CELLS").ok().and_then(|v| v.parse().ok()).unwrap_or(16384.0);
    Some(Tables::new(&shapes, cells, |a, b, r| {
        let n = Nfp::new(&tab.sh[a].parts, &tab.sh[b].parts, r);
        (0..n.bb.len()).map(|k| Poly { bb: n.bb[k], e: n.e[n.at[k] as usize..n.at[k + 1] as usize].iter().map(|e| [e.n[0], e.n[1], e.c]).collect() }).collect()
    }))
}

/// A piece: type, position, +1 / -1 for 0 / 180 degrees
pub type Pose = (usize, P2, f64);

impl Tab {
    pub fn new(outlines: impl Iterator<Item = Vec<P2>>) -> Tab {
        let sh: Vec<Shape> = outlines.map(|v| Shape { r: v.iter().map(|p| p[0].hypot(p[1])).fold(1.0, f64::max), parts: convex_parts(&v), conv: convex_hull(&v), hull: v }).collect();
        let n = sh.len() * sh.len() * 2;
        Tab { bb: sh.iter().map(|s| crate::compact::bbox(&s.hull)).collect(), sh, parts: (0..n).map(|_| OnceLock::new()).collect(), hulls: (0..n).map(|_| OnceLock::new()).collect() }
    }
    /// Box of a placed piece
    pub fn bbox(&self, p: &Pose) -> [f64; 4] {
        let b = self.bb[p.0];
        let b = if p.2 > 0.0 { b } else { [-b[2], -b[3], -b[0], -b[1]] };
        [b[0] + p.1[0], b[1] + p.1[1], b[2] + p.1[0], b[3] + p.1[1]]
    }
    /// Calls `f` with the distance (negative: overlap) and the unit normal from a to b for all pairs of parts that are within `reach`.
    /// Pieces whose convex hulls are apart by more than `apart` count as one pair of hulls.
    pub fn near(&self, a: &Pose, b: &Pose, reach: f64, apart: f64, f: &mut impl FnMut(f64, P2)) {
        let (a, b, back) = if a.0 <= b.0 { (a, b, 1.0) } else { (b, a, -1.0) }; // one table for both orders
        let p = [a.2 * (b.1[0] - a.1[0]), a.2 * (b.1[1] - a.1[1])];
        let (r, k) = (a.2 * b.2, (a.0 * self.sh.len() + b.0) * 2 + (a.2 != b.2) as usize);
        let s = a.2 * back;
        if apart < f64::MAX {
            let t = self.hulls[k].get_or_init(|| Nfp::new(std::slice::from_ref(&self.sh[a.0].conv), std::slice::from_ref(&self.sh[b.0].conv), r));
            let Some((d, n)) = t.dist(0, p, reach) else { return };
            if d > apart { f(d, [s * n[0], s * n[1]]); return; }
        }
        let t = self.parts[k].get_or_init(|| Nfp::new(&self.sh[a.0].parts, &self.sh[b.0].parts, r));
        if out(&t.all, p, reach) { return; }
        for k in 0..t.bb.len() { if let Some((d, n)) = t.dist(k, p, reach) { f(d, [s * n[0], s * n[1]]); } }
    }
}

/// Row of the programme: at most two pieces i < j (or NONE), coefficients x_i, y_i, x_j, y_j, period, slack, and the right-hand side
pub struct Row { i: u32, j: u32, u: [f64; 8], b: f64 }

/// min q'x subject to rows <= b over the moves of n pieces, the period (or wall) and the slack
pub struct Lp { n: usize, pub rows: Vec<Row>, pub q: Vec<f64> }

/// Neighbouring rows a..b that touch the same pieces
struct Bl { i: u32, j: u32, a: usize, b: usize }

impl Lp {
    pub fn new(n: usize, cap: usize) -> Lp { let mut q = vec![0.0; 2 * n + 2]; q[2 * n] = 1.0; q[2 * n + 1] = 1000.0; Lp { n, rows: Vec::with_capacity(cap), q } }
    /// g: coefficients of piece i, h: of piece j, w: of the period, s: of the slack
    pub fn add(&mut self, i: u32, g: P2, j: u32, h: P2, w: f64, s: f64, b: f64) {
        let (i, g, j, h) = if i == j { (i, [g[0] + h[0], g[1] + h[1]], NONE, [0.0; 2]) } else if i < j { (i, g, j, h) } else { (j, h, i, g) }; // NONE is the largest number
        self.rows.push(Row { i, j, u: [g[0], g[1], h[0], h[1], w, s, 0.0, 0.0], b });
    }
    pub fn one(&mut self, i: u32, g: P2, w: f64, s: f64, b: f64) { self.add(i, g, NONE, [0.0; 2], w, s, b); }

    fn ax(&self, bl: &[Bl], x: &[f64], out: &mut [f64]) {
        let n2 = 2 * self.n;
        for b in bl {
            let mut y = [0.0, 0.0, 0.0, 0.0, x[n2], x[n2 + 1], 0.0, 0.0];
            if b.i != NONE { let k = 2 * b.i as usize; y[0] = x[k]; y[1] = x[k + 1]; }
            if b.j != NONE { let k = 2 * b.j as usize; y[2] = x[k]; y[3] = x[k + 1]; }
            for (r, o) in self.rows[b.a..b.b].iter().zip(&mut out[b.a..b.b]) {
                let mut t = [0.0; 4];
                for c in 0..4 { t[c] = r.u[c + 4].mul_add(y[c + 4], r.u[c] * y[c]); }
                *o = (t[0] + t[1]) + (t[2] + t[3]);
            }
        }
    }
    fn atz(&self, bl: &[Bl], z: &[f64]) -> Vec<f64> {
        let n2 = 2 * self.n;
        let mut v = vec![0.0; n2 + 2];
        for b in bl {
            let mut t = [0.0; 8];
            for (r, z) in self.rows[b.a..b.b].iter().zip(&z[b.a..b.b]) { for c in 0..8 { t[c] = r.u[c].mul_add(*z, t[c]); } }
            v[n2] += t[4]; v[n2 + 1] += t[5];
            if b.i != NONE { let k = 2 * b.i as usize; v[k] += t[0]; v[k + 1] += t[1]; }
            if b.j != NONE { let k = 2 * b.j as usize; v[k] += t[2]; v[k + 1] += t[3]; }
        }
        v
    }
    /// Interior-point method as in `lp.rs`. Returns the moves, the period and the slack; None if it does not converge
    pub fn solve(&self, tol: f64) -> Option<(Vec<f64>, usize)> { self.solve_dual(tol).map(|r| (r.0, r.1)) }
    /// Contact force on every piece for the multipliers of `solve_dual`, as a share of the force that pushes the wall: half of the sum over its contacts
    pub fn load(&self, z: &[f64]) -> Vec<f64> {
        let mut f = vec![0.0; self.n];
        for (r, z) in self.rows.iter().zip(z).filter(|(r, _)| r.u[5] != 0.0) { // rows with slack are contacts, the others limit the step
            for (p, o) in [(r.i, 0), (r.j, 2)] { if p != NONE { f[p as usize] += 0.5 * z * r.u[o].hypot(r.u[o + 1]); } }
        }
        f
    }
    /// `solve` with the multipliers of the rows
    pub fn solve_dual(&self, tol: f64) -> Option<(Vec<f64>, usize, Vec<f64>)> {
        let (m, nn) = (self.rows.len(), 2 * self.n + 2);
        let (iw, is) = (nn - 2, nn - 1);
        let mut bl: Vec<Bl> = vec![];
        for (k, r) in self.rows.iter().enumerate() { match bl.last_mut() { Some(b) if b.i == r.i && b.j == r.j => b.b = k + 1, _ => bl.push(Bl { i: r.i, j: r.j, a: k, b: k + 1 }) } }
        let band = 2 * (bl.iter().filter(|b| b.j != NONE).map(|b| (b.j - b.i) as usize).max().unwrap_or(0) + 1);
        let banded = band + 24 < nn;
        let rhs: Vec<f64> = self.rows.iter().map(|r| r.b).collect();
        // start inside the feasible region (slack > 0) with multipliers that already balance the large price of the slack
        let sl0 = self.rows.iter().filter(|r| r.u[5] != 0.0).map(|r| r.b / r.u[5]).fold(0.0, f64::max) + 0.1;
        let mut x = vec![0.0; nn]; x[is] = sl0;
        let mut s: Vec<f64> = self.rows.iter().map(|r| (r.b - r.u[5] * sl0).max(0.05)).collect();
        let mu0 = self.q[is] / self.rows.iter().zip(&s).map(|(r, s)| -r.u[5] / s).sum::<f64>().max(1e-9);
        let mut z: Vec<f64> = s.iter().map(|s| mu0 / s).collect();
        let v = || vec![0.0; m];
        let (mut ax, mut adx, mut tm, mut d, mut rp, mut ds, mut dz, mut rc) = (v(), v(), v(), v(), v(), v(), v(), v());
        let mut h = vec![0.0f64; nn * nn];
        for it in 0..50 {
            self.ax(&bl, &x, &mut ax);
            let mut pinf = 0.0f64;
            for k in 0..m { rp[k] = rhs[k] - ax[k] - s[k]; }
            for r in &rp { if r.abs() > pinf { pinf = r.abs(); } }
            let mu = dot(&s, &z) / m as f64;
            let rd: Vec<f64> = self.atz(&bl, &z).iter().zip(&self.q).map(|(a, q)| -q - a).collect();
            let dinf = rd.iter().map(|v| v.abs()).fold(0.0, f64::max);
            if !mu.is_finite() { return None; }
            if mu * m as f64 <= tol && pinf <= 1e-6 && dinf <= 1e-4 { return Some((x, it, z)); }
            // normal matrix; outside the band it stays zero
            if banded { for k in 0..nn { let r = &mut h[k * nn..(k + 1) * nn]; r[k..(k + band + 4).min(nn)].fill(0.0); r[iw.max(k)..].fill(0.0); } } else { h.fill(0.0); }
            for k in 0..m { d[k] = z[k] / s[k]; }
            for b in &bl {
                let mut e = [[0.0; 8]; 6];
                for (r, d) in self.rows[b.a..b.b].iter().zip(&d[b.a..b.b]) { for k in 0..6 { let t = d * r.u[k]; for c in 0..8 { e[k][c] = r.u[c].mul_add(t, e[k][c]); } } }
                h[iw * nn + iw] += e[4][4]; h[iw * nn + is] += e[4][5]; h[is * nn + is] += e[5][5];
                for (p, o) in [(b.i, 0), (b.j, 2)] {
                    if p == NONE { continue; }
                    let c = 2 * p as usize;
                    for u in 0..2 {
                        let r = &mut h[(c + u) * nn..(c + u + 1) * nn];
                        for v in u..2 { r[c + v] += e[o + u][o + v]; }
                        if o == 0 && b.j != NONE { let c = 2 * b.j as usize; r[c] += e[u][2]; r[c + 1] += e[u][3]; }
                        r[iw] += e[o + u][4]; r[is] += e[o + u][5];
                    }
                }
            }
            if !(if banded { cholesky_band(&mut h, nn, band) } else { cholesky(&mut h, nn) }) { return None; }
            let mut dx = vec![];
            let mut al = (0.0, 0.0);
            for pass in 0..2 {
                {
                    let (s, z, ds, dz, rc, d, rp, tm) = (&s[..m], &z[..m], &ds[..m], &dz[..m], &mut rc[..m], &d[..m], &rp[..m], &mut tm[..m]);
                    if pass == 0 { for k in 0..m { rc[k] = -s[k] * z[k]; } } else {
                        let aff = (0..m).map(|k| (s[k] + al.0 * ds[k]) * (z[k] + al.1 * dz[k])).sum::<f64>() / m as f64;
                        let sg = (aff / mu).powi(3) * mu;
                        for k in 0..m { rc[k] = sg - s[k] * z[k] - ds[k] * dz[k]; }
                    }
                    for k in 0..m { rc[k] /= s[k]; tm[k] = rc[k] - d[k] * rp[k]; }
                }
                dx = self.atz(&bl, &tm).iter().zip(&rd).map(|(t, r)| r - t).collect();
                back(&h, nn, if banded { band + 4 } else { nn }, &mut dx);
                self.ax(&bl, &dx, &mut adx);
                {
                    let (adx, ds, dz, rc, d, rp) = (&adx[..m], &mut ds[..m], &mut dz[..m], &rc[..m], &d[..m], &rp[..m]);
                    for k in 0..m { ds[k] = rp[k] - adx[k]; dz[k] = rc[k] - d[k] * ds[k]; }
                }
                al = (max_step(&s, &ds), max_step(&z, &dz));
            }
            let (ap, ad) = ((0.995 * al.0).min(1.0), (0.995 * al.1).min(1.0));
            for (x, d) in x.iter_mut().zip(&dx) { *x += ap * d; }
            for (s, d) in s.iter_mut().zip(&ds) { *s = (*s + ap * d).max(1e-14); }
            for (z, d) in z.iter_mut().zip(&dz) { *z = (*z + ad * d).max(1e-14); }
        }
        None
    }
}

/// Solves U'U x = g in place; row i of U ends `band` columns after the diagonal, apart from the last two columns
fn back(h: &[f64], n: usize, band: usize, g: &mut [f64]) {
    let end = |i: usize| (i + band).min(n);
    for i in 0..n {
        let (u, e) = (&h[i * n..(i + 1) * n], end(i));
        g[i] /= u[i]; let f = -g[i];
        for (y, x) in g[i + 1..e].iter_mut().zip(&u[i + 1..e]) { *y = f.mul_add(*x, *y); }
        for c in e.max(n - 2).max(i + 1)..n { g[c] += f * u[c]; }
    }
    for i in (0..n).rev() {
        let (u, e) = (&h[i * n..(i + 1) * n], end(i));
        let mut t = dot(&u[i + 1..e], &g[i + 1..e]);
        for c in e.max(n - 2).max(i + 1)..n { t += u[c] * g[c]; }
        g[i] = (g[i] - t) / u[i];
    }
}

#[cfg(test)]
pub mod tests {
    use super::*;
    use crate::compact::{pose, sep};
    use crate::inst::{Inst, Pl};
    use jagua_rs::geometry::DTransformation;
    use rand::{RngExt, SeedableRng, rngs::SmallRng};

    pub fn inst(file: &str) -> Inst { Inst::load_rot(&format!("{}/../data/{file}", env!("CARGO_MANIFEST_DIR")), Some(vec![0.0, 180.0])).unwrap() }
    /// One set of pieces in columns of boxes, turned at random and moved by up to `jit`: some overlap, some are apart. Returns the length too
    pub fn layout(inst: &Inst, rng: &mut SmallRng, jit: f64) -> (Vec<Pl>, f64) {
        let tab = inst.tab(false);
        let (mut x, mut y, mut wide, mut o) = (5.0, 5.0, 0.0f64, vec![]);
        for (i, p) in inst.pieces.iter().enumerate() { for _ in 0..p.qty {
            let sg = if rng.random_bool(0.5) { 1.0 } else { -1.0 };
            let b = tab.bbox(&(i, [0.0; 2], sg));
            if y + b[3] - b[1] > inst.w - 5.0 { x += wide; y = 5.0; wide = 0.0; }
            let c = [x - b[0] + rng.random_range(-jit..jit), y - b[1] + rng.random_range(-jit..jit)];
            o.push((i, DTransformation::new(if sg > 0.0 { 0.0 } else { std::f32::consts::PI }, (c[0] as f32, c[1] as f32))));
            y += b[3] - b[1]; wide = wide.max(b[2] - b[0]);
        } }
        (o, x + wide)
    }
    #[test]
    fn distance() {
        let (t, mut rng) = (inst("real100/real_000.json"), SmallRng::seed_from_u64(1));
        let tab = t.tab(false);
        let (mut apart, mut deep) = (0, 0);
        for _ in 0..3000 {
            let mut p = || -> Pose { (rng.random_range(0..tab.sh.len()), [rng.random_range(-300.0..300.0), rng.random_range(-300.0..300.0)], if rng.random_bool(0.5) { 1.0 } else { -1.0 }) };
            let (a, b) = (p(), p());
            let turn = |p: &Pose| if p.2 > 0.0 { 0.0 } else { std::f64::consts::PI };
            let mut want = vec![];
            for q in &tab.sh[a.0].parts { for r in &tab.sh[b.0].parts { let (d, n, _) = sep(&pose(q, a.1, turn(&a)), &pose(r, b.1, turn(&b))); if d <= 40.0 { want.push((d, n)); } } }
            let mut got = vec![];
            tab.near(&a, &b, 40.0, f64::MAX, &mut |d, n| got.push((d, n)));
            assert_eq!(want.len(), got.len());
            let by = |x: &(f64, P2), y: &(f64, P2)| x.0.total_cmp(&y.0);
            want.sort_by(by); got.sort_by(by);
            for (w, g) in want.iter().zip(&got) { assert!((w.0 - g.0).abs() < 1e-6, "{w:?} {g:?}"); if w.0 > 0.0 { apart += 1; } else { deep += 1; } }
            // the normal leads from a to b: moving b along it by t makes the distance larger by t
            if let ([_], [(d, n)]) = (&want[..], &got[..]) {
                let c = (b.0, [b.1[0] + 2.0 * n[0], b.1[1] + 2.0 * n[1]], b.2);
                tab.near(&a, &c, 50.0, f64::MAX, &mut |e, _| if (e - d - 2.0).abs() > 1e-6 && e < d + 2.0 { panic!("{d} -> {e}") });
            }
        }
        assert!(apart > 100 && deep > 100, "{apart} {deep}");
    }

    /// Looked-up overlaps against the exact distance and against the evaluator for any angle; losses against the latter
    #[cfg(feature = "simd")]
    #[test]
    fn lookup() {
        use sparrow::eval::fast::{Geo, pair};
        for (file, seed) in [("real100/real_000.json", 1), ("real100/real_007.json", 2), ("real100/real_042.json", 3), ("stress/concave.json", 4), ("stress/mixed_circles.json", 5)] {
            let (t, mut rng) = (inst(file), SmallRng::seed_from_u64(seed));
            let (tab, clock) = (t.tab(false), std::time::Instant::now());
            let g = tables(&t).unwrap();
            let clock = clock.elapsed();
            let geo: Vec<[Geo; 2]> = t.items.iter().map(|i| { let mut a = Geo::default(); a.load(i.shape_cd()); let mut b = a.clone(); b.rotate_from(&a, (0.0, -1.0)); [a, b] }).collect();
            let (mut hits, mut edge, mut err, mut worst) = (0, 0, vec![], 0.0f32);
            for x in 0..40_000 {
                let mut any = || (rng.random_range(0..geo.len()), rng.random_range(0..2usize));
                let ((a, ra), (b, rb)) = (any(), any());
                let (ga, gb) = (&geo[a][ra], &geo[b][rb]);
                // anywhere in reach, then half of the time moved to the border of the overlap
                let mut p = [0, 1].map(|c| rng.random_range(gb.bb[c] - ga.bb[c + 2]..gb.bb[c + 2] - ga.bb[c]) as f64);
                let sg = |r: usize| if r == 0 { 1.0 } else { -1.0 };
                let near = |p: P2| { let mut d = (f64::MAX, [0.0; 2]); tab.near(&(b, [0.0; 2], sg(rb)), &(a, p, sg(ra)), 1e4, f64::MAX, &mut |e, n| if e < d.0 { d = (e, n); }); d };
                if x % 2 == 0 { for _ in 0..4 { let (d, n) = near(p); let e = d + rng.random_range(-0.05..0.05); p = [p[0] - e * n[0], p[1] - e * n[1]]; } }
                let q = (p[0] as f32, p[1] as f32);
                let d = near([q.0 as f64, q.1 as f64]).0;
                let (v, w) = (g.loss((a, ra, q), (b, rb, (0.0, 0.0))), pair(ga, q, gb));
                let moved = g.loss((a, ra, (q.0 + 512.0, q.1)), (b, rb, (512.0, 0.0)));
                assert!(d.abs() < 2e-3 || (v - moved).abs() <= 1e-4 * v, "{file} at {q:?}: loss {v}, both pieces moved {moved}");
                if d.abs() < 2e-3 { edge += 1; continue; }
                assert_eq!(v > 0.0, d < 0.0, "{file} types {a} {b} turned {ra} {rb} at {q:?}: distance {d}, loss {v} / {w}");
                if d.abs() > 0.02 { assert_eq!(w > 0.0, d < 0.0, "{file} types {a} {b} turned {ra} {rb} at {q:?}: distance {d}, old loss {w}"); }
                if v > 0.0 && w > 0.0 { hits += 1; let e = (v - w).abs() / w; worst = worst.max(e); err.push(e); }
            }
            err.sort_by(f32::total_cmp);
            eprintln!("{file}: {} types, tables {:.1} MB in {:.0} ms; {hits} overlaps, {edge} on the border; loss off by {:.2}% (median) {:.2}% (95%) {:.1}% (worst)", geo.len(), g.bytes() as f64 / 1e6, clock.as_secs_f64() * 1e3, err[err.len() / 2] * 100.0, err[err.len() * 95 / 100] * 100.0, worst * 100.0);
            assert!(hits > 5000 && err[err.len() / 2] < 0.02 && err[err.len() * 95 / 100] < 0.1);
        }
    }

    /// Whole evaluations and tracked losses in a periodic block and on a plain strip: the same as with the evaluator for any angle
    #[cfg(feature = "simd")]
    #[test]
    fn evaluator() {
        use jagua_rs::probs::spp::entities::{SPPlacement, SPProblem};
        use sparrow::eval::{fast::FastEvaluator, nfp::{self, NfpEvaluator}, sample_eval::{SampleEval, SampleEvaluator}};
        use sparrow::quantify::tracker::{CollisionTracker, Period};
        let val = |e: SampleEval| match e { SampleEval::Collision { loss } => loss, SampleEval::Clear { .. } => 0.0, _ => f32::INFINITY };
        for (file, seed, periodic) in [("real100/real_000.json", 1, true), ("real100/real_042.json", 2, true), ("real100/real_000.json", 3, false)] {
            let (t, mut rng) = (inst(file), SmallRng::seed_from_u64(seed));
            let g = tables(&t).unwrap();
            let (pls, w) = layout(&t, &mut rng, 15.0);
            let per = periodic.then(|| Period::new(w as f32 * 0.9, t.dmax + 2.0));
            let mut prob = SPProblem::new(t.sp(1, per.map_or(w as f32, |p| p.container_width()))).unwrap();
            for &(item_idx, d) in &pls { let (x, y) = d.translation(); prob.place_item(SPPlacement { item_idx, d_transf: per.map_or(d, |p| p.wrap(DTransformation::new(d.rotation(), (x + p.m, y)))) }); }
            let l = prob.layout();
            let ct = CollisionTracker::new_periodic(l, per);
            let (mut n, mut bad, mut hits, mut ev, mut secs) = (0, 0, 0, 0, [0.0; 2]);
            for pk in l.placed_items().keys() {
                let mut old = vec![]; let mut new = vec![];
                let (a, b) = (sparrow::eval::fast::losses(l, pk, per, |q, v| old.push((q, v))), nfp::losses(&g, l, pk, per, &mut |q, v| new.push((q, v))).unwrap());
                assert!((a - b).abs() <= 1e-3 * a, "{file}: container {a} {b}");
                let sum = |v: &[(_, f32)]| v.iter().map(|x| x.1).sum::<f32>();
                assert!(old.len() == new.len() && old.iter().zip(&new).all(|(a, b)| a.0 == b.0) && (sum(&old) - sum(&new)).abs() <= 0.03 * sum(&old), "{file}: {old:?} {new:?}");
                hits += old.len();
                let (item, pi) = (l.placed_items()[pk].item(), &l.placed_items()[pk]);
                let (mut e, mut f) = (FastEvaluator::new(l, item, pk, &ct), NfpEvaluator::new(&g, l, item, pk, &ct).unwrap());
                let ps: Vec<DTransformation> = (0..400).map(|i| { let s = [1.0f32, 10.0, 100.0, 1000.0][i % 4]; let (x, y) = pi.d_transf().translation();
                    DTransformation::new(if i % 3 == 0 { std::f32::consts::PI } else { 0.0 }, (x + rng.random_range(-1.0..1.0) * s, y + rng.random_range(-1.0..1.0) * s)) }).collect();
                let c = std::time::Instant::now(); let x: Vec<f32> = ps.iter().map(|d| val(e.evaluate_sample(*d, None))).collect(); secs[0] += c.elapsed().as_secs_f64();
                let c = std::time::Instant::now(); let y: Vec<f32> = ps.iter().map(|d| val(f.evaluate_sample(*d, None))).collect(); secs[1] += c.elapsed().as_secs_f64();
                for (d, (x, y)) in ps.iter().zip(x.iter().zip(&y)) {
                    ev += 1;
                    if (*x == 0.0) != (*y == 0.0) { bad += 1; } else { assert!((x - y).abs() <= 0.12 * x, "{file} {d:?}: {x} {y}"); }
                    // a bound just below the loss rejects the pose, one just above does not
                    if *y > 0.0 { n += 1; assert!(val(f.evaluate_sample(*d, Some(SampleEval::Collision { loss: y * 0.999 }))) == f32::INFINITY && val(f.evaluate_sample(*d, Some(SampleEval::Collision { loss: y * 1.001 }))) == *y); }
                }
            }
            eprintln!("{file} periodic {periodic}: {} pieces, {hits} overlaps, {ev} poses ({n} with loss), verdict differs in {bad}; {:.0} -> {:.0} ns per pose", pls.len(), secs[0] / ev as f64 * 1e9, secs[1] / ev as f64 * 1e9);
            assert!(hits > 10 && bad * 1000 <= ev);
        }
    }
}
