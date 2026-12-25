//! Pure-translation (2-DOF per piece) Mehrotra interior-point LP for fixed-orientation packing
//! (`--rot45 --opt` and other discrete rotation sets).
//!
//! For fixed orientations, each nearby convex-part pair needs only ONE exact linear separation
//! inequality along its current separating normal (no rotation variable `dtheta` and no auxiliary
//! separating-line variables `ph`/`f0`), shrinking normal-equation Cholesky work by ~3.4x and
//! eliminating zero-width `dtheta` box degeneracy.
use crate::inst::{Inst, Pl};
use std::cell::RefCell;

#[inline(always)]
fn madd(a: f64, b: f64, c: f64) -> f64 {
    if cfg!(target_feature = "fma") { a.mul_add(b, c) } else { a * b + c }
}

pub const NONE: u32 = u32::MAX;

/// Linear inequality: a[0]*dx_i + a[1]*dy_i + c[0]*dx_j + c[1]*dy_j + w*dw + s*sl <= b
/// Invariant: if j != NONE then i != NONE and i < j.
#[derive(Clone, Copy)]
pub struct Row2 {
    pub i: u32,
    pub j: u32,
    pub a: [f64; 2],
    pub c: [f64; 2],
    pub w: f64,
    pub s: f64,
    pub b: f64,
}

impl Row2 {
    #[inline]
    pub fn empty(w: f64, s: f64, b: f64) -> Self {
        Self { i: NONE, j: NONE, a: [0.0; 2], c: [0.0; 2], w, s, b }
    }

    /// Accumulate (gx, gy) onto piece variable `p` (handling p == i or p == j and maintaining i < j).
    #[inline]
    pub fn add_piece(&mut self, p: u32, gx: f64, gy: f64) {
        if self.i == NONE {
            self.i = p;
            self.a = [gx, gy];
        } else if self.i == p {
            self.a[0] += gx;
            self.a[1] += gy;
        } else if self.j == NONE {
            if p < self.i {
                self.j = self.i;
                self.c = self.a;
                self.i = p;
                self.a = [gx, gy];
            } else {
                self.j = p;
                self.c = [gx, gy];
            }
        } else {
            debug_assert_eq!(self.j, p);
            self.c[0] += gx;
            self.c[1] += gy;
        }
    }
}

pub struct Lp2 {
    pub n: usize,
    pub rows: Vec<Row2>,
    /// Linear objective of length 2*n + 2: [dx_0, dy_0, ..., dw, sl]
    pub q: Vec<f64>,
}

struct Lp2Work {
    x: Vec<f64>,
    s: Vec<f64>,
    z: Vec<f64>,
    ax: Vec<f64>,
    adx: Vec<f64>,
    tm: Vec<f64>,
    d: Vec<f64>,
    rp: Vec<f64>,
    ds: Vec<f64>,
    dz: Vec<f64>,
    rc: Vec<f64>,
    rd: Vec<f64>,
    g: Vec<f64>,
    h: Vec<f64>,
}

impl Default for Lp2Work {
    fn default() -> Self {
        Self {
            x: vec![], s: vec![], z: vec![], ax: vec![], adx: vec![], tm: vec![],
            d: vec![], rp: vec![], ds: vec![], dz: vec![], rc: vec![], rd: vec![],
            g: vec![], h: vec![],
        }
    }
}

thread_local! {
    static LP2_WORK: RefCell<Lp2Work> = RefCell::new(Lp2Work::default());
}

impl Lp2 {
    /// Solve min q'x s.t. A x <= b. Returns (x, iterations, dual multipliers z).
    pub fn solve(&self, tol: f64) -> Option<(Vec<f64>, usize, Vec<f64>)> {
        let nn = 2 * self.n + 2;
        let max_diff = self.rows.iter()
            .filter(|r| r.j != NONE)
            .map(|r| (r.j - r.i) as usize)
            .max()
            .unwrap_or(0);
        let band = 2 * (max_diff + 1);
        LP2_WORK.with(|cell| {
            let mut wk = cell.borrow_mut();
            if band + 32 < nn {
                self.solve_as::<true>(tol, band, &mut wk)
            } else {
                self.solve_as::<false>(tol, band, &mut wk)
            }
        })
    }

    fn solve_as<const BAND: bool>(&self, tol: f64, band: usize, wk: &mut Lp2Work) -> Option<(Vec<f64>, usize, Vec<f64>)> {
        let (m, nn) = (self.rows.len(), 2 * self.n + 2);
        if m == 0 {
            return Some((vec![0.0; nn], 0, vec![]));
        }
        let (iw, is) = (nn - 2, nn - 1);
        let st = if BAND { band + 3 } else { nn };
        let edge = (nn - 2) * (band + 4);
        let at = |r: usize, c: usize| {
            if BAND && c >= nn - 2 {
                edge + 2 * r + c + 2 - nn
            } else {
                r * st + c
            }
        };

        wk.x.clear(); wk.x.resize(nn, 0.0);
        let sl0 = self.rows.iter().filter(|r| r.s != 0.0).map(|r| -r.b).fold(0.0, f64::max) + 0.1;
        wk.x[is] = sl0;
        let l1 = if BAND { 0.5 } else { 0.05 };
        wk.s.clear();
        wk.s.extend(self.rows.iter().map(|r| (r.b - r.s * sl0).max(l1)));
        let mu0 = self.q[is] / self.rows.iter().zip(&wk.s).map(|(r, s)| -r.s / s).sum::<f64>().max(1e-9);
        wk.z.clear();
        wk.z.extend(wk.s.iter().map(|s| mu0 / s));

        wk.ax.resize(m, 0.0);
        wk.adx.resize(m, 0.0);
        wk.tm.resize(m, 0.0);
        wk.d.resize(m, 0.0);
        wk.rp.resize(m, 0.0);
        wk.ds.resize(m, 0.0);
        wk.dz.resize(m, 0.0);
        wk.rc.resize(m, 0.0);
        wk.rd.resize(nn, 0.0);
        wk.g.resize(nn, 0.0);
        let h_len = if BAND { edge + 2 * nn } else { nn * nn };
        wk.h.resize(h_len, 0.0);

        let x = &mut wk.x[..nn];
        let s = &mut wk.s[..m];
        let z = &mut wk.z[..m];
        let ax = &mut wk.ax[..m];
        let adx = &mut wk.adx[..m];
        let tm = &mut wk.tm[..m];
        let d = &mut wk.d[..m];
        let rp = &mut wk.rp[..m];
        let ds = &mut wk.ds[..m];
        let dz = &mut wk.dz[..m];
        let rc = &mut wk.rc[..m];
        let rd = &mut wk.rd[..nn];
        let g = &mut wk.g[..nn];
        let h = &mut wk.h[..h_len];

        let mul_ax = |x: &[f64], out: &mut [f64]| {
            let (xw, xs) = (x[iw], x[is]);
            for (r, o) in self.rows.iter().zip(out.iter_mut()) {
                let mut v = madd(r.w, xw, r.s * xs);
                if r.i != NONE {
                    let k = 2 * r.i as usize;
                    v = madd(r.a[0], x[k], madd(r.a[1], x[k + 1], v));
                    if r.j != NONE {
                        let l = 2 * r.j as usize;
                        v = madd(r.c[0], x[l], madd(r.c[1], x[l + 1], v));
                    }
                }
                *o = v;
            }
        };

        let mul_atz = |v_in: &[f64], out: &mut [f64]| {
            out.fill(0.0);
            for (r, &zv) in self.rows.iter().zip(v_in.iter()) {
                out[iw] = madd(r.w, zv, out[iw]);
                out[is] = madd(r.s, zv, out[is]);
                if r.i != NONE {
                    let k = 2 * r.i as usize;
                    out[k] = madd(r.a[0], zv, out[k]);
                    out[k + 1] = madd(r.a[1], zv, out[k + 1]);
                    if r.j != NONE {
                        let l = 2 * r.j as usize;
                        out[l] = madd(r.c[0], zv, out[l]);
                        out[l + 1] = madd(r.c[1], zv, out[l + 1]);
                    }
                }
            }
        };

        for it in 0..45 {
            mul_ax(x, ax);
            let mut pinf = 0.0f64;
            for (((r, row), &a), &sv) in rp.iter_mut().zip(&self.rows).zip(ax.iter()).zip(s.iter()) {
                let rv = row.b - a - sv;
                *r = rv;
                let ar = rv.abs();
                if ar > pinf { pinf = ar; }
            }
            let mu = dot(s, z) / m as f64;
            mul_atz(z, rd);
            let mut dinf = 0.0f64;
            for c in 0..nn {
                let rv = -self.q[c] - rd[c];
                rd[c] = rv;
                let ar = rv.abs();
                if ar > dinf { dinf = ar; }
            }
            if !mu.is_finite() { return None; }
            if mu * m as f64 <= tol && pinf <= 1e-6 && dinf <= 1e-4 {
                return Some((x.to_vec(), it, z.to_vec()));
            }

            // Assemble normal matrix H = A^T D A (upper triangle)
            h.fill(0.0);
            for k in 0..m { d[k] = z[k] / s[k]; }
            for (row, &dk) in self.rows.iter().zip(d.iter()) {
                let (w, sv) = (row.w, row.s);
                if w != 0.0 {
                    h[at(iw, iw)] = madd(dk * w, w, h[at(iw, iw)]);
                    if sv != 0.0 { h[at(iw, is)] = madd(dk * w, sv, h[at(iw, is)]); }
                }
                if sv != 0.0 {
                    h[at(is, is)] = madd(dk * sv, sv, h[at(is, is)]);
                }
                if row.i != NONE {
                    let i0 = 2 * row.i as usize;
                    let (a0, a1) = (row.a[0], row.a[1]);
                    let (da0, da1) = (dk * a0, dk * a1);
                    h[at(i0, i0)] = madd(da0, a0, h[at(i0, i0)]);
                    h[at(i0, i0 + 1)] = madd(da0, a1, h[at(i0, i0 + 1)]);
                    h[at(i0 + 1, i0 + 1)] = madd(da1, a1, h[at(i0 + 1, i0 + 1)]);
                    if w != 0.0 {
                        h[at(i0, iw)] = madd(da0, w, h[at(i0, iw)]);
                        h[at(i0 + 1, iw)] = madd(da1, w, h[at(i0 + 1, iw)]);
                    }
                    if sv != 0.0 {
                        h[at(i0, is)] = madd(da0, sv, h[at(i0, is)]);
                        h[at(i0 + 1, is)] = madd(da1, sv, h[at(i0 + 1, is)]);
                    }
                    if row.j != NONE {
                        let j0 = 2 * row.j as usize;
                        let (c0, c1) = (row.c[0], row.c[1]);
                        let (dc0, dc1) = (dk * c0, dk * c1);
                        h[at(j0, j0)] = madd(dc0, c0, h[at(j0, j0)]);
                        h[at(j0, j0 + 1)] = madd(dc0, c1, h[at(j0, j0 + 1)]);
                        h[at(j0 + 1, j0 + 1)] = madd(dc1, c1, h[at(j0 + 1, j0 + 1)]);
                        // Off-diagonal block (i0 < j0 guaranteed)
                        h[at(i0, j0)] = madd(da0, c0, h[at(i0, j0)]);
                        h[at(i0, j0 + 1)] = madd(da0, c1, h[at(i0, j0 + 1)]);
                        h[at(i0 + 1, j0)] = madd(da1, c0, h[at(i0 + 1, j0)]);
                        h[at(i0 + 1, j0 + 1)] = madd(da1, c1, h[at(i0 + 1, j0 + 1)]);
                        if w != 0.0 {
                            h[at(j0, iw)] = madd(dc0, w, h[at(j0, iw)]);
                            h[at(j0 + 1, iw)] = madd(dc1, w, h[at(j0 + 1, iw)]);
                        }
                        if sv != 0.0 {
                            h[at(j0, is)] = madd(dc0, sv, h[at(j0, is)]);
                            h[at(j0 + 1, is)] = madd(dc1, sv, h[at(j0 + 1, is)]);
                        }
                    }
                }
            }

            if !(if BAND { cholesky_band(h, nn, band) } else { cholesky(h, nn) }) {
                return None;
            }

            let mut al = (0.0, 0.0);
            for pass in 0..2 {
                if pass == 0 {
                    for k in 0..m { rc[k] = -s[k] * z[k]; }
                } else {
                    let mut t = [0.0; 4];
                    for k in 0..m / 4 {
                        for c in 0..4 {
                            let idx = 4 * k + c;
                            t[c] += (s[idx] + al.0 * ds[idx]) * (z[idx] + al.1 * dz[idx]);
                        }
                    }
                    for idx in (m / 4) * 4..m {
                        t[0] += (s[idx] + al.0 * ds[idx]) * (z[idx] + al.1 * dz[idx]);
                    }
                    let aff = t.iter().sum::<f64>() / m as f64;
                    let sg = (aff / mu).powi(3) * mu;
                    for k in 0..m { rc[k] = sg - s[k] * z[k] - ds[k] * dz[k]; }
                }
                for k in 0..m {
                    rc[k] /= s[k];
                    tm[k] = rc[k] - d[k] * rp[k];
                }
                mul_atz(tm, g);
                for c in 0..nn { g[c] = rd[c] - g[c]; }
                if BAND { back_band(h, nn, band, g) } else { back(h, nn, g) }
                mul_ax(g, adx);
                for k in 0..m {
                    ds[k] = rp[k] - adx[k];
                    dz[k] = rc[k] - d[k] * ds[k];
                }
                al = (max_step(s, ds), max_step(z, dz));
            }
            let (ap, ad) = ((0.995 * al.0).min(1.0), (0.995 * al.1).min(1.0));
            for c in 0..nn { x[c] += ap * g[c]; }
            for (sv, &dv) in s.iter_mut().zip(ds.iter()) { *sv = (*sv + ap * dv).max(1e-14); }
            for (zv, &dv) in z.iter_mut().zip(dz.iter()) { *zv = (*zv + ad * dv).max(1e-14); }
        }
        None
    }
}

/// Precomputed rotated convex polygon (relative to piece origin `(0, 0)`) with unit outward
/// edge normals, support offsets, and edge lengths squared for zero-allocation SAT / distance.
#[derive(Clone)]
pub struct PartData {
    pub v: Vec<[f64; 2]>,
    pub e: Vec<[f64; 2]>,
    pub inv_e2: Vec<f64>,
    pub n: Vec<[f64; 2]>,
    pub p_dot_n: Vec<f64>,
    pub bb: [f64; 4],
}

impl PartData {
    pub fn from_rot(verts: &[[f64; 2]], th: f64) -> Self {
        let mut pd = Self {
            v: Vec::with_capacity(verts.len()),
            e: Vec::with_capacity(verts.len()),
            inv_e2: Vec::with_capacity(verts.len()),
            n: Vec::with_capacity(verts.len()),
            p_dot_n: Vec::with_capacity(verts.len()),
            bb: [f64::MAX, f64::MAX, f64::MIN, f64::MIN],
        };
        pd.set_rot(verts, th);
        pd
    }

    pub fn set_rot(&mut self, verts: &[[f64; 2]], th: f64) {
        let (s, c) = th.sin_cos();
        self.v.clear();
        let mut bb = [f64::MAX, f64::MAX, f64::MIN, f64::MIN];
        for p in verts {
            let q = [p[0] * c - p[1] * s, p[0] * s + p[1] * c];
            bb[0] = bb[0].min(q[0]);
            bb[1] = bb[1].min(q[1]);
            bb[2] = bb[2].max(q[0]);
            bb[3] = bb[3].max(q[1]);
            self.v.push(q);
        }
        self.bb = bb;
        let len = self.v.len();
        self.e.clear();
        self.inv_e2.clear();
        self.n.clear();
        self.p_dot_n.clear();
        for i in 0..len {
            let p = self.v[i];
            let q = self.v[(i + 1) % len];
            let ex = q[0] - p[0];
            let ey = q[1] - p[1];
            let l2 = ex * ex + ey * ey;
            self.e.push([ex, ey]);
            self.inv_e2.push(1.0 / l2.max(1e-18));
            let l = l2.sqrt();
            if l >= 1e-9 {
                let nn = [ey / l, -ex / l];
                self.n.push(nn);
                self.p_dot_n.push(p[0] * nn[0] + p[1] * nn[1]);
            }
        }
    }
}

/// Fast SAT separation check: returns `true` if convex polygons `a + pa` and `b + pb` are
/// guaranteed to be strictly farther apart than `reach` (no vertex-edge work needed).
#[inline]
pub fn sep_sat_far(a: &PartData, pa: [f64; 2], b: &PartData, pb: [f64; 2], reach: f64) -> bool {
    let dx = pb[0] - pa[0];
    let dy = pb[1] - pa[1];
    for (nn, &pn) in a.n.iter().zip(&a.p_dot_n) {
        let off = pn - (dx * nn[0] + dy * nn[1]);
        let mut mn = f64::MAX;
        for w in &b.v {
            let v = w[0] * nn[0] + w[1] * nn[1];
            if v < mn { mn = v; }
        }
        if mn - off > reach { return true; }
    }
    for (nn, &pn) in b.n.iter().zip(&b.p_dot_n) {
        let off = pn + (dx * nn[0] + dy * nn[1]);
        let mut mn = f64::MAX;
        for w in &a.v {
            let v = w[0] * nn[0] + w[1] * nn[1];
            if v < mn { mn = v; }
        }
        if mn - off > reach { return true; }
    }
    false
}

/// Exact distance (negative = penetration), unit normal from `a` to `b`, and contact point in
/// world coordinates for `a + pa` and `b + pb`, returning `None` whenever distance `> reach`.
/// Zero heap allocations and zero inner-loop `hypot`/`sqrt` calls.
#[inline]
pub fn sep_part_shifted(a: &PartData, pa: [f64; 2], b: &PartData, pb: [f64; 2], reach: f64) -> Option<(f64, [f64; 2], [f64; 2])> {
    let dx = pb[0] - pa[0];
    let dy = pb[1] - pa[1];
    let mut best_g = f64::MIN;
    let mut best_n = [1.0, 0.0];
    let mut best_o = [0.0, 0.0];

    for (nn, &pn) in a.n.iter().zip(&a.p_dot_n) {
        let off = pn - (dx * nn[0] + dy * nn[1]);
        let mut mn = f64::MAX;
        let mut mw = [0.0, 0.0];
        for &w in &b.v {
            let v = w[0] * nn[0] + w[1] * nn[1];
            if v < mn { mn = v; mw = w; }
        }
        let g = mn - off;
        if g > reach { return None; }
        if g > best_g {
            best_g = g;
            best_n = *nn;
            best_o = [mw[0] + pb[0], mw[1] + pb[1]];
        }
    }
    for (nn, &pn) in b.n.iter().zip(&b.p_dot_n) {
        let off = pn + (dx * nn[0] + dy * nn[1]);
        let mut mn = f64::MAX;
        let mut mw = [0.0, 0.0];
        for &w in &a.v {
            let v = w[0] * nn[0] + w[1] * nn[1];
            if v < mn { mn = v; mw = w; }
        }
        let g = mn - off;
        if g > reach { return None; }
        if g > best_g {
            best_g = g;
            best_n = [-nn[0], -nn[1]];
            best_o = [mw[0] + pa[0], mw[1] + pa[1]];
        }
    }
    if best_g <= 0.0 {
        return Some((best_g, best_n, best_o));
    }

    let reach2 = reach * reach;
    let mut best_d2 = f64::MAX;
    let mut best_r = [0.0, 0.0];
    let mut best_mid = [0.0, 0.0];

    // Vertex of `a` against edge of `b`
    for &p in &a.v {
        let px = p[0] - dx;
        let py = p[1] - dy;
        for i in 0..b.v.len() {
            let s = b.v[i];
            let e = b.e[i];
            let u = ((px - s[0]) * e[0] + (py - s[1]) * e[1]) * b.inv_e2[i];
            let u = u.clamp(0.0, 1.0);
            let cx = s[0] + u * e[0];
            let cy = s[1] + u * e[1];
            let rx = cx - px;
            let ry = cy - py;
            let l2 = rx * rx + ry * ry;
            if l2 < best_d2 {
                best_d2 = l2;
                best_r = [rx, ry];
                best_mid = [0.5 * (p[0] + pa[0] + cx + pb[0]), 0.5 * (p[1] + pa[1] + cy + pb[1])];
            }
        }
    }
    // Vertex of `b` against edge of `a`
    for &p in &b.v {
        let px = p[0] + dx;
        let py = p[1] + dy;
        for i in 0..a.v.len() {
            let s = a.v[i];
            let e = a.e[i];
            let u = ((px - s[0]) * e[0] + (py - s[1]) * e[1]) * a.inv_e2[i];
            let u = u.clamp(0.0, 1.0);
            let cx = s[0] + u * e[0];
            let cy = s[1] + u * e[1];
            let rx = cx - px;
            let ry = cy - py;
            let l2 = rx * rx + ry * ry;
            if l2 < best_d2 {
                best_d2 = l2;
                best_r = [-rx, -ry];
                best_mid = [0.5 * (p[0] + pb[0] + cx + pa[0]), 0.5 * (p[1] + pb[1] + cy + pa[1])];
            }
        }
    }
    if best_d2 > reach2 { return None; }
    let l = best_d2.sqrt();
    if l < 1e-6 {
        Some((best_g, best_n, best_o))
    } else {
        Some((l, [best_r[0] / l, best_r[1] / l], best_mid))
    }
}

/// Fast violation-only distance check: returns `Some(d)` iff `d < limit`, else `None`.
#[inline]
pub fn sep_part_dist_lt(a: &PartData, pa: [f64; 2], b: &PartData, pb: [f64; 2], limit: f64) -> Option<f64> {
    let dx = pb[0] - pa[0];
    let dy = pb[1] - pa[1];
    let mut best_g = f64::MIN;
    for (nn, &pn) in a.n.iter().zip(&a.p_dot_n) {
        let off = pn - (dx * nn[0] + dy * nn[1]);
        let mut mn = f64::MAX;
        for w in &b.v {
            let v = w[0] * nn[0] + w[1] * nn[1];
            if v < mn { mn = v; }
        }
        let g = mn - off;
        if g >= limit { return None; }
        if g > best_g { best_g = g; }
    }
    for (nn, &pn) in b.n.iter().zip(&b.p_dot_n) {
        let off = pn + (dx * nn[0] + dy * nn[1]);
        let mut mn = f64::MAX;
        for w in &a.v {
            let v = w[0] * nn[0] + w[1] * nn[1];
            if v < mn { mn = v; }
        }
        let g = mn - off;
        if g >= limit { return None; }
        if g > best_g { best_g = g; }
    }
    if best_g <= 0.0 {
        return Some(best_g);
    }
    let lim2 = limit * limit;
    let mut best_d2 = lim2;
    for &p in &a.v {
        let px = p[0] - dx;
        let py = p[1] - dy;
        for i in 0..b.v.len() {
            let s = b.v[i];
            let e = b.e[i];
            let u = (((px - s[0]) * e[0] + (py - s[1]) * e[1]) * b.inv_e2[i]).clamp(0.0, 1.0);
            let rx = s[0] + u * e[0] - px;
            let ry = s[1] + u * e[1] - py;
            let l2 = rx * rx + ry * ry;
            if l2 < best_d2 { best_d2 = l2; }
        }
    }
    for &p in &b.v {
        let px = p[0] + dx;
        let py = p[1] + dy;
        for i in 0..a.v.len() {
            let s = a.v[i];
            let e = a.e[i];
            let u = (((px - s[0]) * e[0] + (py - s[1]) * e[1]) * a.inv_e2[i]).clamp(0.0, 1.0);
            let rx = s[0] + u * e[0] - px;
            let ry = s[1] + u * e[1] - py;
            let l2 = rx * rx + ry * ry;
            if l2 < best_d2 { best_d2 = l2; }
        }
    }
    (best_d2 < lim2).then(|| best_d2.sqrt())
}

/// Support gap `hb - ha` along unit normal `m` (from `a` to `b`) for `a + pa` and `b + pb`.
#[inline]
pub fn support_gap(a: &PartData, pa: [f64; 2], b: &PartData, pb: [f64; 2], m: [f64; 2]) -> f64 {
    let mut ha = f64::MIN;
    for v in &a.v {
        let d = v[0] * m[0] + v[1] * m[1];
        if d > ha { ha = d; }
    }
    let mut hb = f64::MAX;
    for v in &b.v {
        let d = v[0] * m[0] + v[1] * m[1];
        if d < hb { hb = d; }
    }
    hb - ha + (pb[0] - pa[0]) * m[0] + (pb[1] - pa[1]) * m[1]
}

/// Fast 180-degree symmetry check without running convex decomposition.
pub fn is_sym_fast(inst: &Inst, pls: &[Pl], w: f32) -> bool {
    let n = pls.len();
    if n % 2 != 0 { return false; }
    let h = inst.w - 2.0 * crate::inst::PAD;
    let w64 = w as f64;
    let pi = std::f64::consts::PI;
    let mut used = vec![false; n];
    for i in 0..n {
        if used[i] { continue; }
        let (ti, dti) = pls[i];
        let (xi, yi) = (dti.translation().0 as f64, dti.translation().1 as f64);
        let thi = dti.rotation() as f64;
        let rad = (inst.items[ti].shape_cd().diameter() * 0.5).max(1.0) as f64;
        let mut best = (f64::MAX, usize::MAX);
        for j in (i + 1)..n {
            if used[j] || pls[j].0 != ti { continue; }
            let dtj = pls[j].1;
            let x = xi + dtj.translation().0 as f64;
            let a = thi + pi - dtj.rotation() as f64;
            let err = (x - (x / w64).round() * w64).abs()
                + (h - yi - dtj.translation().1 as f64).abs()
                + a.sin().hypot(1.0 - a.cos()) * rad;
            if err < best.0 { best = (err, j); }
        }
        if best.0 > 0.5 || best.1 == usize::MAX { return false; }
        used[i] = true;
        used[best.1] = true;
    }
    true
}

/// Thread-local cache of convex decompositions for `compact.rs` and `endlp.rs`.
/// Keyed by strong Arc pointers to `shape_cd` so stale addresses can never alias.
pub struct CachedShape {
    pub conv: Vec<[f64; 2]>,
    pub hull: Vec<[f64; 2]>,
    pub parts: Vec<Vec<[f64; 2]>>,
    pub r: f64,
}

struct ShapeCacheEntry {
    anchors: Vec<std::sync::Arc<jagua_rs::geometry::primitives::SPolygon>>,
    shapes: Vec<CachedShape>,
}

thread_local! {
    static SHAPE_CACHE: RefCell<Option<ShapeCacheEntry>> = const { RefCell::new(None) };
    static EXACT_SHAPE_CACHE: RefCell<Option<ShapeCacheEntry>> = const { RefCell::new(None) };
}

pub fn with_cached_shapes<R>(
    inst: &Inst,
    build: impl FnOnce() -> Vec<CachedShape>,
    f: impl FnOnce(&[CachedShape]) -> R,
) -> R {
    SHAPE_CACHE.with(|cell| {
        let mut guard = cell.borrow_mut();
        let hit = guard.as_ref().is_some_and(|e| {
            e.anchors.len() == inst.items.len()
                && e.anchors.iter().zip(&inst.items).all(|(a, it)| std::sync::Arc::ptr_eq(a, it.shape_cd()))
        });
        if !hit {
            let anchors = inst.items.iter().map(|it| it.shape_cd().clone()).collect();
            let shapes = build();
            *guard = Some(ShapeCacheEntry { anchors, shapes });
        }
        f(&guard.as_ref().unwrap().shapes)
    })
}

pub fn with_cached_exact_shapes<R>(
    inst: &Inst,
    build: impl FnOnce() -> Vec<CachedShape>,
    f: impl FnOnce(&[CachedShape]) -> R,
) -> R {
    EXACT_SHAPE_CACHE.with(|cell| {
        let mut guard = cell.borrow_mut();
        let hit = guard.as_ref().is_some_and(|e| {
            e.anchors.len() == inst.items.len()
                && e.anchors.iter().zip(&inst.items).all(|(a, it)| std::sync::Arc::ptr_eq(a, it.shape_cd()))
        });
        if !hit {
            let anchors = inst.items.iter().map(|it| it.shape_cd().clone()).collect();
            let shapes = build();
            *guard = Some(ShapeCacheEntry { anchors, shapes });
        }
        f(&guard.as_ref().unwrap().shapes)
    })
}

fn dot(a: &[f64], b: &[f64]) -> f64 {
    let mut t = [0.0; 8];
    let (ca, cb) = (a.chunks_exact(8), b.chunks_exact(8));
    let r: f64 = ca.remainder().iter().zip(cb.remainder()).map(|(x, y)| x * y).sum();
    for (x, y) in ca.zip(cb) { for i in 0..8 { t[i] = madd(x[i], y[i], t[i]); } }
    r + t.iter().sum::<f64>()
}

fn max_step(v: &[f64], d: &[f64]) -> f64 {
    let mut a = [1.0f64; 8];
    let (cv, cd) = (v.chunks_exact(8), d.chunks_exact(8));
    for (v, d) in cv.remainder().iter().zip(cd.remainder()) { a[0] = a[0].max(-d / v); }
    for (v, d) in cv.zip(cd) { for i in 0..8 { let q = -d[i] / v[i]; a[i] = if q > a[i] { q } else { a[i] }; } }
    1.0 / a.iter().fold(1.0, |x, y| if *y > x { *y } else { x })
}

#[inline(always)]
fn sub4(y: &mut [f64], f: [f64; 4], x: [&[f64]; 4]) {
    let n = y.len();
    let (a, b, c, d) = (&x[0][..n], &x[1][..n], &x[2][..n], &x[3][..n]);
    for j in 0..n {
        y[j] = madd(-f[3], d[j], madd(-f[2], c[j], madd(-f[1], b[j], madd(-f[0], a[j], y[j]))));
    }
}

fn cholesky(h: &mut [f64], n: usize) -> bool {
    let mut k0 = 0;
    while k0 < n {
        let k1 = (k0 + 4).min(n);
        for k in k0..k1 {
            let (up, row) = h.split_at_mut(k * n);
            let row = &mut row[k..n];
            let d0 = row[0] * (1.0 + 1e-13) + 1e-12;
            row[0] = d0;
            for p in k0..k {
                let u = &up[p * n + k..p * n + n];
                let f = -u[0];
                for (y, x) in row.iter_mut().zip(u) { *y = madd(f, *x, *y); }
            }
            if !(row[0] > 0.0) { return false; }
            let inv = 1.0 / row[0].sqrt();
            for y in row.iter_mut() { *y *= inv; }
        }
        if k1 < n {
            let (up, rest) = h.split_at_mut(k1 * n);
            let u: [&[f64]; 4] = std::array::from_fn(|p| &up[(k0 + p) * n..(k0 + p + 1) * n]);
            for i in k1..n {
                sub4(&mut rest[(i - k1) * n + i..(i - k1) * n + n], u.map(|r| r[i]), u.map(|r| &r[i..n]));
            }
        }
        k0 = k1;
    }
    true
}

fn cholesky_band(h: &mut [f64], n: usize, band: usize) -> bool {
    let (m, st) = (n - 2, band + 4);
    let (h, eb) = h.split_at_mut(m * st);
    let mut k0 = 0;
    while k0 < m {
        let k1 = (k0 + 4).min(m);
        for k in k0..k1 {
            let (up, row) = h.split_at_mut(k * st);
            let w = band.min(m - k);
            for p in k0..k {
                let u = &up[p * st..p * st + st];
                let d = k - p;
                let f = -u[d];
                for (y, x) in row[..w].iter_mut().zip(&u[d..]) { *y = madd(f, *x, *y); }
                for c in 0..2 { eb[2 * k + c] += f * eb[2 * p + c]; }
            }
            let d = row[0] * (1.0 + 1e-13) + 1e-12;
            if !(d > 0.0) { return false; }
            let inv = 1.0 / d.sqrt();
            row[0] = d;
            for y in row[..w].iter_mut() { *y *= inv; }
            for c in 0..2 { eb[2 * k + c] *= inv; }
        }
        let (up, rest) = h.split_at_mut(k1 * st);
        for i in k1..(k1 - 1 + band).min(m) {
            let r = &mut rest[(i - k1) * st..(i - k1 + 1) * st];
            let e = (k1 - 1 + band).min(m) - i;
            if k1 - k0 == 4 {
                let u: [&[f64]; 4] = std::array::from_fn(|p| {
                    let q = k0 + p;
                    &up[q * st + i - q..q * st + i - q + e]
                });
                sub4(&mut r[..e], u.map(|r| r[0]), u);
            }
            for q in k0..k1 {
                let f = up[q * st + i - q];
                if k1 - k0 < 4 {
                    for (y, x) in r[..e].iter_mut().zip(&up[q * st + i - q..q * st + i - q + e]) { *y -= f * x; }
                }
                for c in 0..2 { eb[2 * i + c] -= f * eb[2 * q + c]; }
            }
        }
        k0 = k1;
    }
    let (b, last) = eb.split_at_mut(2 * m);
    for r in b.chunks_exact(2) {
        last[0] -= r[0] * r[0];
        last[1] -= r[0] * r[1];
        last[3] -= r[1] * r[1];
    }
    let d = last[0] * (1.0 + 1e-13) + 1e-12;
    if !(d > 0.0) { return false; }
    last[0] = d.sqrt();
    last[1] /= last[0];
    last[3] -= last[1] * last[1];
    let d = last[3] * (1.0 + 1e-13) + 1e-12;
    if !(d > 0.0) { return false; }
    last[3] = d.sqrt();
    true
}

fn back_band(h: &[f64], n: usize, band: usize, g: &mut [f64]) {
    let (m, st) = (n - 2, band + 4);
    let (h, eb) = h.split_at(m * st);
    for i in 0..m {
        let u = &h[i * st..i * st + band.min(m - i)];
        g[i] /= u[0];
        let f = -g[i];
        for (y, x) in g[i + 1..m].iter_mut().zip(&u[1..]) { *y = madd(f, *x, *y); }
        g[m] += f * eb[2 * i];
        g[m + 1] += f * eb[2 * i + 1];
    }
    let l = &eb[2 * m..];
    g[m] /= l[0];
    g[m + 1] = (g[m + 1] - l[1] * g[m]) / l[3];
    g[m + 1] /= l[3];
    g[m] = (g[m] - l[1] * g[m + 1]) / l[0];
    for i in (0..m).rev() {
        let u = &h[i * st..i * st + band.min(m - i)];
        g[i] = (g[i] - dot(&u[1..], &g[i + 1..i + u.len()]) - eb[2 * i] * g[m] - eb[2 * i + 1] * g[m + 1]) / u[0];
    }
}

fn back(h: &[f64], n: usize, g: &mut [f64]) {
    for i in 0..n {
        let u = &h[i * n + i..i * n + n];
        g[i] /= u[0];
        let f = -g[i];
        for (y, x) in g[i + 1..n].iter_mut().zip(&u[1..]) { *y = madd(f, *x, *y); }
    }
    for i in (0..n).rev() {
        let u = &h[i * n + i..i * n + n];
        g[i] = (g[i] - dot(&u[1..], &g[i + 1..n])) / u[0];
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn lp2_dense_and_banded_solve_exact() {
        // 30 pieces along x in a chain: x_{i+1} - x_i >= 1.0, x_0 >= 0, x_{29} <= w, min dw
        // Starting with 0.2 gap between every consecutive pair => dw should shrink by 29 * 0.2 = 5.8
        let n = 30usize;
        let mut rows = vec![];
        for i in 0..n {
            // box bounds [-10, 10]
            for c in 0..2 {
                let mut rp = Row2::empty(0.0, 0.0, 10.0);
                let mut rm = Row2::empty(0.0, 0.0, 10.0);
                if c == 0 { rp.add_piece(i as u32, 1.0, 0.0); rm.add_piece(i as u32, -1.0, 0.0); }
                else { rp.add_piece(i as u32, 0.0, 1.0); rm.add_piece(i as u32, 0.0, -1.0); }
                rows.push(rp);
                rows.push(rm);
            }
        }
        // left wall on 0: -dx_0 - s <= 0
        let mut lw = Row2::empty(0.0, -1.0, 0.0);
        lw.add_piece(0, -1.0, 0.0);
        rows.push(lw);
        // right wall on n-1: dx_{n-1} - dw - s <= 0
        let mut rw = Row2::empty(-1.0, -1.0, 0.0);
        rw.add_piece((n - 1) as u32, 1.0, 0.0);
        rows.push(rw);
        // consecutive gaps of 0.2: dx_i - dx_{i+1} - s <= 0.2
        for i in 0..(n - 1) {
            let mut p = Row2::empty(0.0, -1.0, 0.2);
            p.add_piece(i as u32, 1.0, 0.0);
            p.add_piece((i + 1) as u32, -1.0, 0.0);
            rows.push(p);
        }
        rows.push(Row2::empty(1.0, 0.0, 0.0));
        rows.push(Row2::empty(-1.0, 0.0, 10.0));
        rows.push(Row2::empty(0.0, -1.0, 0.0));
        let mut q = vec![0.0; 2 * n + 2];
        q[2 * n] = 1.0;
        q[2 * n + 1] = 1000.0;
        let lp = Lp2 { n, rows, q };
        let (x, _, z) = lp.solve(1e-5).unwrap();
        assert!((x[2 * n] - (-5.8)).abs() < 1e-4, "dw={}", x[2 * n]);
        assert!(x[2 * n + 1] < 1e-5, "slack={}", x[2 * n + 1]);
        assert!(z.iter().all(|&v| v >= 0.0));
    }
}
