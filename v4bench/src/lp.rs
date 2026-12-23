//! Interior-point solver (Mehrotra predictor-corrector) for the compaction LP: min q'x subject to A x <= b.
//! Every row touches at most one piece (3 variables), the period, the slack and the two line variables of one pair of parts. The line
//! variables are eliminated pair by pair, which leaves one small dense system over the piece variables.
pub struct Row { pub i: u32, pub p: u32, pub g: [f64; 3], pub w: f64, pub s: f64, pub l: [f64; 2], pub b: f64 }
pub const NONE: u32 = u32::MAX;


pub struct Lp { pub n: usize, pub pairs: Vec<(u32, u32)>, pub rows: Vec<Row>, pub q: Vec<f64> } // q: 3n + 2 values

struct V { g: Vec<f64>, l: Vec<[f64; 2]> }

impl Lp {
    fn ax(&self, x: &V, out: &mut [f64]) {
        let n3 = 3 * self.n; let (w, s) = (x.g[n3], x.g[n3 + 1]);
        for (r, o) in self.rows.iter().zip(out.iter_mut()) {
            let mut t = r.w * w + r.s * s;
            if r.i != NONE { let k = 3 * r.i as usize; t += r.g[0] * x.g[k] + r.g[1] * x.g[k + 1] + r.g[2] * x.g[k + 2]; }
            if r.p != NONE { let y = x.l[r.p as usize]; t += r.l[0] * y[0] + r.l[1] * y[1]; }
            *o = t;
        }
    }
    fn atz(&self, z: impl Fn(usize) -> f64) -> V {
        let n3 = 3 * self.n; let mut v = V { g: vec![0.0; n3 + 2], l: vec![[0.0; 2]; self.pairs.len()] };
        for (k, r) in self.rows.iter().enumerate() {
            let t = z(k);
            v.g[n3] += r.w * t; v.g[n3 + 1] += r.s * t;
            if r.i != NONE { let k = 3 * r.i as usize; for c in 0..3 { v.g[k + c] += r.g[c] * t; } }
            if r.p != NONE { let y = &mut v.l[r.p as usize]; y[0] += r.l[0] * t; y[1] += r.l[1] * t; }
        }
        v
    }

    /// Returns the piece variables, the period and the slack; None if it does not converge
    pub fn solve(&self, tol: f64) -> Option<(Vec<f64>, usize)> {
        let (m, np, nn) = (self.rows.len(), self.pairs.len(), 3 * self.n + 2);
        let mut x = V { g: vec![0.0; nn], l: vec![[0.0; 2]; np] };
        // start inside the feasible region (slack > 0) with multipliers that already balance the large price of the slack
        let sl0 = self.rows.iter().filter(|r| r.s != 0.0).map(|r| -r.b).fold(0.0, f64::max) + 0.1;
        x.g[nn - 1] = sl0;
        let mut s: Vec<f64> = self.rows.iter().map(|r| (r.b - r.s * sl0).max(0.05)).collect();
        let mu0 = self.q[nn - 1] / self.rows.iter().zip(&s).map(|(r, s)| -r.s / s).sum::<f64>().max(1e-9);
        let mut z: Vec<f64> = s.iter().map(|s| mu0 / s).collect();
        let (mut ax, mut adx) = (vec![0.0; m], vec![0.0; m]);
        let (mut d, mut rp, mut ds, mut dz, mut rc) = (vec![0.0; m], vec![0.0; m], vec![0.0; m], vec![0.0; m], vec![0.0; m]);
        let mut h = vec![0.0f64; nn * nn];
        let mut gl: Vec<[[f64; 2]; 8]> = vec![[[0.0; 2]; 8]; np]; // rows: piece i (3), piece j (3), period, slack
        let mut ll: Vec<[f64; 3]> = vec![[0.0; 3]; np];
        for it in 0..50 {
            self.ax(&x, &mut ax);
            let mut pinf = 0.0f64;
            for k in 0..m { rp[k] = self.rows[k].b - ax[k] - s[k]; pinf = pinf.max(rp[k].abs()); }
            let mu = s.iter().zip(&z).map(|(a, b)| a * b).sum::<f64>() / m as f64;
            let a = self.atz(|k| z[k]);
            let rd = V { g: (0..nn).map(|c| -self.q[c] - a.g[c]).collect(), l: a.l.iter().map(|v| [-v[0], -v[1]]).collect() };
            let dinf = rd.g.iter().map(|v| v.abs()).fold(0.0, f64::max).max(rd.l.iter().map(|v| v[0].abs().max(v[1].abs())).fold(0.0, f64::max));
            if !mu.is_finite() { return None; }
            if std::env::var("LPX").is_ok() { eprintln!("   it {it} gap {:.2e} pinf {pinf:.2e} dinf {dinf:.2e}", mu * m as f64); }
            if mu * m as f64 <= tol && pinf <= 1e-6 && dinf <= 1e-4 { return Some((x.g, it)); }
            // normal matrix
            h.fill(0.0); gl.fill([[0.0; 2]; 8]); ll.fill([1e-10, 0.0, 1e-10]);
            let (iw, is) = (nn - 2, nn - 1);
            for (k, r) in self.rows.iter().enumerate() {
                d[k] = z[k] / s[k]; let t = d[k];
                h[iw * nn + iw] += t * r.w * r.w; h[is * nn + iw] += t * r.s * r.w; h[is * nn + is] += t * r.s * r.s;
                if r.i != NONE {
                    let c = 3 * r.i as usize; let e = [t * r.g[0], t * r.g[1], t * r.g[2]];
                    h[c * nn + c] += e[0] * r.g[0]; h[(c + 1) * nn + c] += e[1] * r.g[0]; h[(c + 1) * nn + c + 1] += e[1] * r.g[1];
                    h[(c + 2) * nn + c] += e[2] * r.g[0]; h[(c + 2) * nn + c + 1] += e[2] * r.g[1]; h[(c + 2) * nn + c + 2] += e[2] * r.g[2];
                    for v in 0..3 { h[iw * nn + c + v] += e[v] * r.w; h[is * nn + c + v] += e[v] * r.s; }
                }
                if r.p != NONE {
                    let p = r.p as usize; let e = [t * r.l[0], t * r.l[1]];
                    ll[p][0] += e[0] * r.l[0]; ll[p][1] += e[0] * r.l[1]; ll[p][2] += e[1] * r.l[1];
                    let o = if r.i == self.pairs[p].0 { 0 } else { 3 };
                    for v in 0..3 { gl[p][o + v][0] += e[0] * r.g[v]; gl[p][o + v][1] += e[1] * r.g[v]; }
                    gl[p][6][0] += e[0] * r.w; gl[p][6][1] += e[1] * r.w; gl[p][7][0] += e[0] * r.s; gl[p][7][1] += e[1] * r.s;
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
                    for v in 0..8 { if ix[v] <= ix[u] { h[ix[u] * nn + ix[v]] -= f[0] * gl[p][v][0] + f[1] * gl[p][v][1]; } }
                }
            }
            if !cholesky(&mut h, nn) { return None; }
            let solve = |r: &V| -> V {
                let mut g = r.g.clone();
                let u: Vec<[f64; 2]> = (0..np).map(|p| { let i = ll[p]; let v = r.l[p]; [i[0] * v[0] + i[1] * v[1], i[1] * v[0] + i[2] * v[1]] }).collect();
                for p in 0..np { let ix = id(p); for c in 0..8 { g[ix[c]] -= gl[p][c][0] * u[p][0] + gl[p][c][1] * u[p][1]; } }
                back(&h, nn, &mut g);
                let l = (0..np).map(|p| { let ix = id(p); let mut v = [0.0; 2]; for c in 0..8 { v[0] += gl[p][c][0] * g[ix[c]]; v[1] += gl[p][c][1] * g[ix[c]]; }
                    let i = ll[p]; [u[p][0] - i[0] * v[0] - i[1] * v[1], u[p][1] - i[1] * v[0] - i[2] * v[1]] }).collect();
                V { g, l }
            };
            let mut dx = V { g: vec![], l: vec![] };
            let mut al = (0.0, 0.0);
            for pass in 0..2 {
                if pass == 0 { for k in 0..m { rc[k] = -s[k] * z[k]; } } else {
                    let aff = (0..m).map(|k| (s[k] + al.0 * ds[k]) * (z[k] + al.1 * dz[k])).sum::<f64>() / m as f64;
                    let sg = (aff / mu).powi(3) * mu;
                    for k in 0..m { rc[k] = sg - s[k] * z[k] - ds[k] * dz[k]; }
                }
                let t = self.atz(|k| rc[k] / s[k] - d[k] * rp[k]);
                let r = V { g: (0..nn).map(|c| rd.g[c] - t.g[c]).collect(), l: (0..np).map(|p| [rd.l[p][0] - t.l[p][0], rd.l[p][1] - t.l[p][1]]).collect() };
                dx = solve(&r);
                self.ax(&dx, &mut adx);
                let (mut ap, mut ad) = (1.0f64, 1.0f64);
                for k in 0..m {
                    ds[k] = rp[k] - adx[k]; dz[k] = rc[k] / s[k] - d[k] * ds[k];
                    if ds[k] < 0.0 { ap = ap.min(-s[k] / ds[k]); }
                    if dz[k] < 0.0 { ad = ad.min(-z[k] / dz[k]); }
                }
                al = (ap, ad);
            }
            let (ap, ad) = ((0.995 * al.0).min(1.0), (0.995 * al.1).min(1.0));
            for c in 0..nn { x.g[c] += ap * dx.g[c]; }
            for p in 0..np { x.l[p][0] += ap * dx.l[p][0]; x.l[p][1] += ap * dx.l[p][1]; }
            for k in 0..m { s[k] = (s[k] + ap * ds[k]).max(1e-14); z[k] = (z[k] + ad * dz[k]).max(1e-14); }
        }
        None
    }
}

fn dot(a: &[f64], b: &[f64]) -> f64 {
    let mut t = [0.0; 8];
    let (ca, cb) = (a.chunks_exact(8), b.chunks_exact(8));
    let r: f64 = ca.remainder().iter().zip(cb.remainder()).map(|(x, y)| x * y).sum();
    for (x, y) in ca.zip(cb) { for i in 0..8 { t[i] = x[i].mul_add(y[i], t[i]); } }
    r + t.iter().sum::<f64>()
}

/// Lower triangle in place, row by row
fn cholesky(h: &mut [f64], n: usize) -> bool {
    for i in 0..n {
        let (up, row) = h.split_at_mut(i * n);
        for j in 0..i { let rj = &up[j * n..j * n + j + 1]; row[j] = (row[j] - dot(&row[..j], &rj[..j])) / rj[j]; }
        let v = row[i] * (1.0 + 1e-13) + 1e-12 - dot(&row[..i], &row[..i]);
        if !(v > 0.0) { return false; }
        row[i] = v.sqrt();
    }
    true
}
fn back(h: &[f64], n: usize, g: &mut [f64]) {
    for i in 0..n { let t = dot(&h[i * n..i * n + i], &g[..i]); g[i] = (g[i] - t) / h[i * n + i]; }
    for i in (0..n).rev() { let v = g[i] / h[i * n + i]; g[i] = v; for j in 0..i { g[j] -= h[i * n + j] * v; } }
}
