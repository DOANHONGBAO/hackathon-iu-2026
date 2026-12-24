//! Interior-point solver (Mehrotra predictor-corrector) for the compaction LP: min q'x subject to A x <= b.
//! Every row touches at most one piece (3 variables), the period, the slack and the two line variables of one pair of parts. The line
//! variables are eliminated pair by pair, which leaves one small dense system over the piece variables.
// Keep these inner products vectorizable on portable builds. A scalar
// mul_add can otherwise become a library call for every coefficient.
#[inline(always)]
fn madd(a: f64, b: f64, c: f64) -> f64 {
    if cfg!(target_feature = "fma") { a.mul_add(b, c) } else { a * b + c }
}

pub struct Row { pub i: u32, pub p: u32, pub g: [f64; 3], pub w: f64, pub s: f64, pub l: [f64; 2], pub b: f64 }
pub const NONE: u32 = u32::MAX;


pub struct Lp { pub n: usize, pub pairs: Vec<(u32, u32)>, pub rows: Vec<Row>, pub q: Vec<f64> } // q: 3n + 2 values

struct V { g: Vec<f64>, l: Vec<[f64; 2]> }

/// Neighbouring rows that touch the same piece and the same pair, with their coefficients side by side: x, y, turn, period, slack, line (2), 0
struct Bl { i: u32, p: u32, a: usize, b: usize }
struct Packed { bl: Vec<Bl>, u: Vec<[f64; 8]>, n3: usize, np: usize }

impl Packed {
    fn new(lp: &Lp) -> Self {
        let mut bl: Vec<Bl> = vec![];
        for (k, r) in lp.rows.iter().enumerate() {
            match bl.last_mut() { Some(b) if b.i == r.i && b.p == r.p => b.b = k + 1, _ => bl.push(Bl { i: r.i, p: r.p, a: k, b: k + 1 }) }
        }
        Packed { bl, u: lp.rows.iter().map(|r| [r.g[0], r.g[1], r.g[2], r.w, r.s, r.l[0], r.l[1], 0.0]).collect(), n3: 3 * lp.n, np: lp.pairs.len() }
    }
    fn ax(&self, x: &V, out: &mut [f64]) {
        let (w, s) = (x.g[self.n3], x.g[self.n3 + 1]);
        for b in &self.bl {
            let mut y = [0.0, 0.0, 0.0, w, s, 0.0, 0.0, 0.0];
            if b.i != NONE { let k = 3 * b.i as usize; y[..3].copy_from_slice(&x.g[k..k + 3]); }
            if b.p != NONE { y[5..7].copy_from_slice(&x.l[b.p as usize]); }
            for (u, o) in self.u[b.a..b.b].iter().zip(&mut out[b.a..b.b]) {
                let mut t = [0.0; 4];
                for c in 0..4 { t[c] = madd(u[c + 4], y[c + 4], u[c] * y[c]); }
                *o = (t[0] + t[1]) + (t[2] + t[3]);
            }
        }
    }
    fn atz(&self, z: &[f64]) -> V {
        let mut v = V { g: vec![0.0; self.n3 + 2], l: vec![[0.0; 2]; self.np] };
        for b in &self.bl {
            let mut t = [0.0; 8];
            for (u, z) in self.u[b.a..b.b].iter().zip(&z[b.a..b.b]) { for c in 0..8 { t[c] = madd(u[c], *z, t[c]); } }
            v.g[self.n3] += t[3]; v.g[self.n3 + 1] += t[4];
            if b.i != NONE { let k = 3 * b.i as usize; for c in 0..3 { v.g[k + c] += t[c]; } }
            if b.p != NONE { let y = &mut v.l[b.p as usize]; y[0] += t[5]; y[1] += t[6]; }
        }
        v
    }
    /// Sum of d * u * u' over the rows of one block
    fn gram(&self, b: &Bl, d: &[f64]) -> [[f64; 8]; 7] {
        let mut h = [[0.0; 8]; 7];
        for (u, d) in self.u[b.a..b.b].iter().zip(&d[b.a..b.b]) { for k in 0..7 { let t = d * u[k]; for c in 0..8 { h[k][c] = madd(u[c], t, h[k][c]); } } }
        h
    }
}

impl Lp {
    /// Returns the primal solution, iteration count and row multipliers; None if it does not converge
    pub fn solve(&self, tol: f64) -> Option<(Vec<f64>, usize, Vec<f64>)> {
        let nn = 3 * self.n + 2;
        let band = 3 * (self.pairs.iter().map(|(i, j)| i.abs_diff(*j) as usize).max().unwrap_or(0) + 1);
        if band + 40 < nn { self.solve_as::<true>(tol, band) } else { self.solve_as::<false>(tol, band) }
    }
    /// BAND: only the `band` columns from the diagonal on are stored for every row, and the last two columns apart
    fn solve_as<const BAND: bool>(&self, tol: f64, band: usize) -> Option<(Vec<f64>, usize, Vec<f64>)> {
        let (m, np, nn) = (self.rows.len(), self.pairs.len(), 3 * self.n + 2);
        let st = if BAND { band + 3 } else { nn }; // distance of two diagonal elements - 1 (band), or of two rows
        let edge = (nn - 2) * (band + 4); // start of the last two columns
        let at = |r: usize, c: usize| if BAND && c >= nn - 2 { edge + 2 * r + c + 2 - nn } else { r * st + c };
        let mut x = V { g: vec![0.0; nn], l: vec![[0.0; 2]; np] };
        // start inside the feasible region (slack > 0) with multipliers that already balance the large price of the slack
        let sl0 = self.rows.iter().filter(|r| r.s != 0.0).map(|r| -r.b).fold(0.0, f64::max) + 0.1;
        x.g[nn - 1] = sl0;
        let l1 = if BAND { 0.5 } else { 0.05 };
        let mut s: Vec<f64> = self.rows.iter().map(|r| (r.b - r.s * sl0).max(l1)).collect();
        let mu0 = self.q[nn - 1] / self.rows.iter().zip(&s).map(|(r, s)| -r.s / s).sum::<f64>().max(1e-9);
        let mut z: Vec<f64> = s.iter().map(|s| mu0 / s).collect();
        let pk = Packed::new(self);
        let rhs: Vec<f64> = self.rows.iter().map(|r| r.b).collect();
        let (mut ax, mut adx) = (vec![0.0; m], vec![0.0; m]);
        let (mut tm, mut d, mut rp, mut ds, mut dz, mut rc) = (vec![0.0; m], vec![0.0; m], vec![0.0; m], vec![0.0; m], vec![0.0; m], vec![0.0; m]);
        let mut h = vec![0.0f64; if BAND { edge + 2 * nn } else { nn * nn }];
        let mut gl: Vec<[[f64; 2]; 8]> = vec![[[0.0; 2]; 8]; np]; // rows: piece i (3), piece j (3), period, slack
        let mut ll: Vec<[f64; 3]> = vec![[0.0; 3]; np];
        for it in 0..50 {
            pk.ax(&x, &mut ax);
            let mut pinf = 0.0f64;
            for (((r, b), a), s) in rp.iter_mut().zip(&rhs).zip(&ax).zip(&s) { *r = b - a - s; }
            for r in &rp { if r.abs() > pinf { pinf = r.abs(); } }
            let mu = dot(&s, &z) / m as f64;
            let a = pk.atz(&z);
            let rd = V { g: (0..nn).map(|c| -self.q[c] - a.g[c]).collect(), l: a.l.iter().map(|v| [-v[0], -v[1]]).collect() };
            let dinf = rd.g.iter().map(|v| v.abs()).fold(0.0, f64::max).max(rd.l.iter().map(|v| v[0].abs().max(v[1].abs())).fold(0.0, f64::max));
            if !mu.is_finite() { return None; }
            if std::env::var("LPX").is_ok() { eprintln!("   it {it} gap {:.2e} pinf {pinf:.2e} dinf {dinf:.2e}", mu * m as f64); }
            if mu * m as f64 <= tol && pinf <= 1e-6 && dinf <= 1e-4 { return Some((x.g, it, z)); }
            // normal matrix
            h.fill(0.0); gl.fill([[0.0; 2]; 8]); ll.fill([1e-10, 0.0, 1e-10]);
            let (iw, is) = (nn - 2, nn - 1);
            for k in 0..m { d[k] = z[k] / s[k]; }
            for b in &pk.bl {
                let e = pk.gram(b, &d);
                h[at(iw, iw)] += e[3][3]; h[at(iw, is)] += e[4][3]; h[at(is, is)] += e[4][4];
                if b.i != NONE {
                    let c = 3 * b.i as usize;
                    for u in 0..3 { for v in u..3 { h[at(c + u, c + v)] += e[u][v]; } h[at(c + u, iw)] += e[3][u]; h[at(c + u, is)] += e[4][u]; }
                }
                if b.p != NONE {
                    let p = b.p as usize;
                    ll[p][0] += e[5][5]; ll[p][1] += e[5][6]; ll[p][2] += e[6][6];
                    if b.i != NONE { let o = if b.i == self.pairs[p].0 { 0 } else { 3 }; for v in 0..3 { gl[p][o + v][0] += e[v][5]; gl[p][o + v][1] += e[v][6]; } }
                    gl[p][6][0] += e[3][5]; gl[p][6][1] += e[3][6]; gl[p][7][0] += e[4][5]; gl[p][7][1] += e[4][6];
                }
            }
            // eliminate the line variables
            let id = |p: usize| { let (i, j) = (3 * self.pairs[p].0 as usize, 3 * self.pairs[p].1 as usize); [i, i + 1, i + 2, j, j + 1, j + 2, iw, is] };
            for p in 0..np {
                let [a, b, c] = ll[p]; let det = a * c - b * b; if !(det > 0.0) { return None; }
                let inv = [c / det, -b / det, a / det]; ll[p] = inv;
                let ix = id(p);
                for u in 0..8 {
                    let f = [gl[p][u][0] * inv[0] + gl[p][u][1] * inv[1], gl[p][u][0] * inv[1] + gl[p][u][1] * inv[2]];
                    for v in 0..8 { if ix[v] >= ix[u] { h[at(ix[u], ix[v])] -= f[0] * gl[p][v][0] + f[1] * gl[p][v][1]; } }
                }
            }
            if !(if BAND { cholesky_band(&mut h, nn, band) } else { cholesky(&mut h, nn) }) { return None; }
            let solve = |r: &V| -> V {
                let mut g = r.g.clone();
                let u: Vec<[f64; 2]> = (0..np).map(|p| { let i = ll[p]; let v = r.l[p]; [i[0] * v[0] + i[1] * v[1], i[1] * v[0] + i[2] * v[1]] }).collect();
                for p in 0..np { let ix = id(p); for c in 0..8 { g[ix[c]] -= gl[p][c][0] * u[p][0] + gl[p][c][1] * u[p][1]; } }
                if BAND { back_band(&h, nn, band, &mut g) } else { back(&h, nn, &mut g) }
                let l = (0..np).map(|p| { let ix = id(p); let mut v = [0.0; 2]; for c in 0..8 { v[0] += gl[p][c][0] * g[ix[c]]; v[1] += gl[p][c][1] * g[ix[c]]; }
                    let i = ll[p]; [u[p][0] - i[0] * v[0] - i[1] * v[1], u[p][1] - i[1] * v[0] - i[2] * v[1]] }).collect();
                V { g, l }
            };
            let mut dx = V { g: vec![], l: vec![] };
            let mut al = (0.0, 0.0);
            for pass in 0..2 {
                {
                    let (s, z, ds, dz, rc, d, rp, tm) = (&s[..m], &z[..m], &ds[..m], &dz[..m], &mut rc[..m], &d[..m], &rp[..m], &mut tm[..m]);
                    if pass == 0 { for k in 0..m { rc[k] = -s[k] * z[k]; } } else {
                        let mut t = [0.0; 4];
                        for k in 0..m / 4 { for c in 0..4 { let k = 4 * k + c; t[c] += (s[k] + al.0 * ds[k]) * (z[k] + al.1 * dz[k]); } }
                        for k in m / 4 * 4..m { t[0] += (s[k] + al.0 * ds[k]) * (z[k] + al.1 * dz[k]); }
                        let aff = t.iter().sum::<f64>() / m as f64;
                        let sg = (aff / mu).powi(3) * mu;
                        for k in 0..m { rc[k] = sg - s[k] * z[k] - ds[k] * dz[k]; }
                    }
                    for k in 0..m { rc[k] /= s[k]; tm[k] = rc[k] - d[k] * rp[k]; }
                }
                let t = pk.atz(&tm);
                let r = V { g: (0..nn).map(|c| rd.g[c] - t.g[c]).collect(), l: (0..np).map(|p| [rd.l[p][0] - t.l[p][0], rd.l[p][1] - t.l[p][1]]).collect() };
                dx = solve(&r);
                pk.ax(&dx, &mut adx);
                {
                    let (adx, ds, dz, rc, d, rp) = (&adx[..m], &mut ds[..m], &mut dz[..m], &rc[..m], &d[..m], &rp[..m]);
                    for k in 0..m { ds[k] = rp[k] - adx[k]; dz[k] = rc[k] - d[k] * ds[k]; }
                }
                al = (max_step(&s, &ds), max_step(&z, &dz));
            }
            let (ap, ad) = ((0.995 * al.0).min(1.0), (0.995 * al.1).min(1.0));
            for c in 0..nn { x.g[c] += ap * dx.g[c]; }
            for p in 0..np { x.l[p][0] += ap * dx.l[p][0]; x.l[p][1] += ap * dx.l[p][1]; }
            for (s, d) in s.iter_mut().zip(&ds) { *s = (*s + ap * d).max(1e-14); }
            for (z, d) in z.iter_mut().zip(&dz) { *z = (*z + ad * d).max(1e-14); }
        }
        None
    }
}

fn dot(a: &[f64], b: &[f64]) -> f64 {
    let mut t = [0.0; 8];
    let (ca, cb) = (a.chunks_exact(8), b.chunks_exact(8));
    let r: f64 = ca.remainder().iter().zip(cb.remainder()).map(|(x, y)| x * y).sum();
    for (x, y) in ca.zip(cb) { for i in 0..8 { t[i] = madd(x[i], y[i], t[i]); } }
    r + t.iter().sum::<f64>()
}

/// Longest step (at most 1) along `d` that keeps `v` positive
fn max_step(v: &[f64], d: &[f64]) -> f64 {
    let mut a = [1.0f64; 8]; // largest ratio -d / v, at least 1
    let (cv, cd) = (v.chunks_exact(8), d.chunks_exact(8));
    for (v, d) in cv.remainder().iter().zip(cd.remainder()) { a[0] = a[0].max(-d / v); }
    for (v, d) in cv.zip(cd) { for i in 0..8 { let q = -d[i] / v[i]; a[i] = if q > a[i] { q } else { a[i] }; } }
    1.0 / a.iter().fold(1.0, |x, y| if *y > x { *y } else { x })
}

/// y -= sum of f[p] * x[p]
#[inline(always)]
fn sub4(y: &mut [f64], f: [f64; 4], x: [&[f64]; 4]) {
    let n = y.len(); let (a, b, c, d) = (&x[0][..n], &x[1][..n], &x[2][..n], &x[3][..n]);
    for j in 0..n { y[j] = madd(-f[3], d[j], madd(-f[2], c[j], madd(-f[1], b[j], madd(-f[0], a[j], y[j])))); }
}

/// H = U' U in place: upper triangle, row by row, four rows at a time
fn cholesky(h: &mut [f64], n: usize) -> bool {
    let mut k0 = 0;
    while k0 < n {
        let k1 = (k0 + 4).min(n);
        for k in k0..k1 {
            let (up, row) = h.split_at_mut(k * n);
            let row = &mut row[k..n];
            let d0 = row[0] * (1.0 + 1e-13) + 1e-12;
            row[0] = d0;
            for p in k0..k { let u = &up[p * n + k..p * n + n]; let f = -u[0]; for (y, x) in row.iter_mut().zip(u) { *y = madd(f, *x, *y); } }
            if !(row[0] > 0.0) { return false; }
            let i = 1.0 / row[0].sqrt();
            for y in row.iter_mut() { *y *= i; }
        }
        if k1 < n {
            let (up, rest) = h.split_at_mut(k1 * n);
            let u: [&[f64]; 4] = std::array::from_fn(|p| &up[(k0 + p) * n..(k0 + p + 1) * n]); // k1 < n: the group has four rows
            for i in k1..n { sub4(&mut rest[(i - k1) * n + i..(i - k1) * n + n], u.map(|r| r[i]), u.map(|r| &r[i..n])); }
        }
        k0 = k1;
    }
    true
}
/// The same for a matrix whose rows end `band` columns after the diagonal, apart from the last two columns. Row k is stored from
/// k * (band + 4) on (three zeros of padding, so that four neighbouring rows can be used together), the last two columns behind all rows.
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
                let u = &up[p * st..p * st + st]; let d = k - p; let f = -u[d];
                for (y, x) in row[..w].iter_mut().zip(&u[d..]) { *y = madd(f, *x, *y); }
                for c in 0..2 { eb[2 * k + c] += f * eb[2 * p + c]; }
            }
            let d = row[0] * (1.0 + 1e-13) + 1e-12;
            if !(d > 0.0) { return false; }
            let i = 1.0 / d.sqrt();
            row[0] = d;
            for y in row[..w].iter_mut() { *y *= i; }
            for c in 0..2 { eb[2 * k + c] *= i; }
        }
        let (up, rest) = h.split_at_mut(k1 * st);
        for i in k1..(k1 - 1 + band).min(m) {
            let r = &mut rest[(i - k1) * st..(i - k1 + 1) * st];
            let e = (k1 - 1 + band).min(m) - i; // columns i .. i + e
            if k1 - k0 == 4 {
                let u: [&[f64]; 4] = std::array::from_fn(|p| { let q = k0 + p; &up[q * st + i - q..q * st + i - q + e] });
                sub4(&mut r[..e], u.map(|r| r[0]), u);
            }
            for q in k0..k1 {
                let f = up[q * st + i - q];
                if k1 - k0 < 4 { for (y, x) in r[..e].iter_mut().zip(&up[q * st + i - q..q * st + i - q + e]) { *y -= f * x; } }
                for c in 0..2 { eb[2 * i + c] -= f * eb[2 * q + c]; }
            }
        }
        k0 = k1;
    }
    let (b, last) = eb.split_at_mut(2 * m);
    for r in b.chunks_exact(2) { last[0] -= r[0] * r[0]; last[1] -= r[0] * r[1]; last[3] -= r[1] * r[1]; }
    let d = last[0] * (1.0 + 1e-13) + 1e-12;
    if !(d > 0.0) { return false; }
    last[0] = d.sqrt(); last[1] /= last[0];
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
        g[i] /= u[0]; let f = -g[i];
        for (y, x) in g[i + 1..m].iter_mut().zip(&u[1..]) { *y = madd(f, *x, *y); }
        g[m] += f * eb[2 * i]; g[m + 1] += f * eb[2 * i + 1];
    }
    let l = &eb[2 * m..];
    g[m] /= l[0]; g[m + 1] = (g[m + 1] - l[1] * g[m]) / l[3];
    g[m + 1] /= l[3]; g[m] = (g[m] - l[1] * g[m + 1]) / l[0];
    for i in (0..m).rev() {
        let u = &h[i * st..i * st + band.min(m - i)];
        g[i] = (g[i] - dot(&u[1..], &g[i + 1..i + u.len()]) - eb[2 * i] * g[m] - eb[2 * i + 1] * g[m + 1]) / u[0];
    }
}
fn back(h: &[f64], n: usize, g: &mut [f64]) {
    for i in 0..n { let u = &h[i * n + i..i * n + n]; g[i] /= u[0]; let f = -g[i]; for (y, x) in g[i + 1..n].iter_mut().zip(&u[1..]) { *y = madd(f, *x, *y); } }
    for i in (0..n).rev() { let u = &h[i * n + i..i * n + n]; g[i] = (g[i] - dot(&u[1..], &g[i + 1..n])) / u[0]; }
}
