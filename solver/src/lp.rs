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

struct LpWork {
    bl: Vec<Bl>,
    u: Vec<[f64; 8]>,
    rhs: Vec<f64>,
    xg: Vec<f64>,
    xl: Vec<[f64; 2]>,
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
    h: Vec<f64>,
    gl: Vec<[[f64; 2]; 8]>,
    ll: Vec<[f64; 3]>,
    atz_g: Vec<f64>,
    atz_l: Vec<[f64; 2]>,
    rd_g: Vec<f64>,
    rd_l: Vec<[f64; 2]>,
    dxg: Vec<f64>,
    dxl: Vec<[f64; 2]>,
    u_buf: Vec<[f64; 2]>,
}

impl LpWork {
    fn new() -> Self {
        Self {
            bl: vec![], u: vec![], rhs: vec![], xg: vec![], xl: vec![], s: vec![], z: vec![],
            ax: vec![], adx: vec![], tm: vec![], d: vec![], rp: vec![], ds: vec![], dz: vec![],
            rc: vec![], h: vec![], gl: vec![], ll: vec![], atz_g: vec![], atz_l: vec![],
            rd_g: vec![], rd_l: vec![], dxg: vec![], dxl: vec![],
            u_buf: vec![],
        }
    }
}

thread_local! {
    static LP_WORK: std::cell::RefCell<LpWork> = std::cell::RefCell::new(LpWork::new());
}

fn ax_slices(bl: &[Bl], u: &[[f64; 8]], n3: usize, xg: &[f64], xl: &[[f64; 2]], out: &mut [f64]) {
    let (w, s) = (xg[n3], xg[n3 + 1]);
    for b in bl {
        if b.p == NONE {
            if b.i != NONE {
                let k = 3 * b.i as usize;
                let (x0, x1, x2) = (xg[k], xg[k + 1], xg[k + 2]);
                for (uu, o) in u[b.a..b.b].iter().zip(&mut out[b.a..b.b]) {
                    *o = madd(uu[4], s, madd(uu[3], w, madd(uu[2], x2, madd(uu[1], x1, uu[0] * x0))));
                }
            } else {
                for (uu, o) in u[b.a..b.b].iter().zip(&mut out[b.a..b.b]) {
                    *o = madd(uu[4], s, uu[3] * w);
                }
            }
            continue;
        }
        let lp = xl[b.p as usize];
        if b.i == NONE {
            for (uu, o) in u[b.a..b.b].iter().zip(&mut out[b.a..b.b]) {
                *o = madd(uu[6], lp[1], uu[5] * lp[0]);
            }
            continue;
        }
        let k = 3 * b.i as usize;
        let y = [xg[k], xg[k + 1], xg[k + 2], w, s, lp[0], lp[1], 0.0];
        for (uu, o) in u[b.a..b.b].iter().zip(&mut out[b.a..b.b]) {
            let mut t = [0.0; 4];
            for c in 0..4 { t[c] = madd(uu[c + 4], y[c + 4], uu[c] * y[c]); }
            *o = (t[0] + t[1]) + (t[2] + t[3]);
        }
    }
}

fn atz_slices(bl: &[Bl], u: &[[f64; 8]], n3: usize, z: &[f64], out_g: &mut [f64], out_l: &mut [[f64; 2]]) {
    out_g.fill(0.0);
    out_l.fill([0.0; 2]);
    for b in bl {
        if b.p == NONE {
            if b.i != NONE {
                let mut t = [0.0; 5];
                for (uu, &zz) in u[b.a..b.b].iter().zip(&z[b.a..b.b]) {
                    for c in 0..5 { t[c] = madd(uu[c], zz, t[c]); }
                }
                let k = 3 * b.i as usize;
                out_g[k] += t[0]; out_g[k + 1] += t[1]; out_g[k + 2] += t[2];
                out_g[n3] += t[3]; out_g[n3 + 1] += t[4];
            } else {
                let (mut tw, mut ts) = (0.0, 0.0);
                for (uu, &zz) in u[b.a..b.b].iter().zip(&z[b.a..b.b]) {
                    tw = madd(uu[3], zz, tw);
                    ts = madd(uu[4], zz, ts);
                }
                out_g[n3] += tw; out_g[n3 + 1] += ts;
            }
            continue;
        }
        if b.i == NONE {
            let (mut t5, mut t6) = (0.0, 0.0);
            for (uu, &zz) in u[b.a..b.b].iter().zip(&z[b.a..b.b]) {
                t5 = madd(uu[5], zz, t5);
                t6 = madd(uu[6], zz, t6);
            }
            let y = &mut out_l[b.p as usize];
            y[0] += t5; y[1] += t6;
            continue;
        }
        let mut t = [0.0; 7];
        for (uu, &zz) in u[b.a..b.b].iter().zip(&z[b.a..b.b]) {
            for c in 0..7 { t[c] = madd(uu[c], zz, t[c]); }
        }
        out_g[n3] += t[3];
        out_g[n3 + 1] += t[4];
        let k = 3 * b.i as usize;
        out_g[k] += t[0]; out_g[k + 1] += t[1]; out_g[k + 2] += t[2];
        let y = &mut out_l[b.p as usize];
        y[0] += t[5]; y[1] += t[6];
    }
}

/// Accumulate block `b`'s upper-triangle Gram contribution directly into `h`, `gl`, `ll`.
#[inline(always)]
fn accum_gram(
    b: &Bl,
    u: &[[f64; 8]],
    d: &[f64],
    pairs: &[(u32, u32)],
    iw: usize,
    is: usize,
    at: impl Fn(usize, usize) -> usize,
    h: &mut [f64],
    gl: &mut [[[f64; 2]; 8]],
    ll: &mut [[f64; 3]],
) {
    if b.p == NONE {
        if b.i == NONE {
            let (mut e33, mut e43, mut e44) = (0.0, 0.0, 0.0);
            for (uu, &dd) in u[b.a..b.b].iter().zip(&d[b.a..b.b]) {
                let d3 = dd * uu[3];
                let d4 = dd * uu[4];
                e33 = madd(uu[3], d3, e33);
                e43 = madd(uu[3], d4, e43);
                e44 = madd(uu[4], d4, e44);
            }
            h[at(iw, iw)] += e33; h[at(iw, is)] += e43; h[at(is, is)] += e44;
        } else {
            let mut e = [0.0f64; 15]; // 00,01,02,11,12,22, 30,31,32,33, 40,41,42,43,44
            for (uu, &dd) in u[b.a..b.b].iter().zip(&d[b.a..b.b]) {
                let (u0, u1, u2, u3, u4) = (uu[0], uu[1], uu[2], uu[3], uu[4]);
                let d0 = dd * u0; let d1 = dd * u1; let d2 = dd * u2; let d3 = dd * u3; let d4 = dd * u4;
                e[0] = madd(u0, d0, e[0]); e[1] = madd(u1, d0, e[1]); e[2] = madd(u2, d0, e[2]);
                e[3] = madd(u1, d1, e[3]); e[4] = madd(u2, d1, e[4]); e[5] = madd(u2, d2, e[5]);
                e[6] = madd(u0, d3, e[6]); e[7] = madd(u1, d3, e[7]); e[8] = madd(u2, d3, e[8]); e[9] = madd(u3, d3, e[9]);
                e[10] = madd(u0, d4, e[10]); e[11] = madd(u1, d4, e[11]); e[12] = madd(u2, d4, e[12]); e[13] = madd(u3, d4, e[13]); e[14] = madd(u4, d4, e[14]);
            }
            let c = 3 * b.i as usize;
            h[at(c, c)] += e[0]; h[at(c, c + 1)] += e[1]; h[at(c, c + 2)] += e[2];
            h[at(c + 1, c + 1)] += e[3]; h[at(c + 1, c + 2)] += e[4]; h[at(c + 2, c + 2)] += e[5];
            h[at(c, iw)] += e[6]; h[at(c + 1, iw)] += e[7]; h[at(c + 2, iw)] += e[8];
            h[at(c, is)] += e[10]; h[at(c + 1, is)] += e[11]; h[at(c + 2, is)] += e[12];
            h[at(iw, iw)] += e[9]; h[at(iw, is)] += e[13]; h[at(is, is)] += e[14];
        }
        return;
    }
    let p = b.p as usize;
    if b.i == NONE {
        let (mut l0, mut l1, mut l2) = (0.0, 0.0, 0.0);
        for (uu, &dd) in u[b.a..b.b].iter().zip(&d[b.a..b.b]) {
            let d5 = dd * uu[5];
            let d6 = dd * uu[6];
            l0 = madd(uu[5], d5, l0);
            l1 = madd(uu[6], d5, l1);
            l2 = madd(uu[6], d6, l2);
        }
        ll[p][0] += l0; ll[p][1] += l1; ll[p][2] += l2;
        return;
    }
    // Contact block: both piece `b.i` and pair `b.p` active. Only upper-triangle 7x7 needed (28 FMAs/row).
    let mut e = [[0.0f64; 7]; 7];
    for (uu, &dd) in u[b.a..b.b].iter().zip(&d[b.a..b.b]) {
        for k in 0..7 {
            let t = dd * uu[k];
            for c in k..7 { e[k][c] = madd(uu[c], t, e[k][c]); }
        }
    }
    let c = 3 * b.i as usize;
    h[at(c, c)] += e[0][0]; h[at(c, c + 1)] += e[0][1]; h[at(c, c + 2)] += e[0][2];
    h[at(c + 1, c + 1)] += e[1][1]; h[at(c + 1, c + 2)] += e[1][2]; h[at(c + 2, c + 2)] += e[2][2];
    h[at(c, iw)] += e[0][3]; h[at(c + 1, iw)] += e[1][3]; h[at(c + 2, iw)] += e[2][3];
    h[at(c, is)] += e[0][4]; h[at(c + 1, is)] += e[1][4]; h[at(c + 2, is)] += e[2][4];
    h[at(iw, iw)] += e[3][3]; h[at(iw, is)] += e[3][4]; h[at(is, is)] += e[4][4];
    ll[p][0] += e[5][5]; ll[p][1] += e[5][6]; ll[p][2] += e[6][6];
    let o = if b.i == pairs[p].0 { 0 } else { 3 };
    let glp = &mut gl[p];
    glp[o][0] += e[0][5]; glp[o][1] += e[0][6];
    glp[o + 1][0] += e[1][5]; glp[o + 1][1] += e[1][6];
    glp[o + 2][0] += e[2][5]; glp[o + 2][1] += e[2][6];
    glp[6][0] += e[3][5]; glp[6][1] += e[3][6];
    glp[7][0] += e[4][5]; glp[7][1] += e[4][6];
}

impl Lp {
    /// Zero-allocation-per-iteration solver reusing thread-local scratch buffers (`--opt`).
    pub fn solve_fast(&self, tol: f64) -> Option<(Vec<f64>, usize, Vec<f64>)> {
        let nn = 3 * self.n + 2;
        let band = 3 * (self.pairs.iter().map(|(i, j)| i.abs_diff(*j) as usize).max().unwrap_or(0) + 1);
        LP_WORK.with_borrow_mut(|wk| {
            if band + 40 < nn { self.solve_fast_as::<true>(tol, band, wk) }
            else { self.solve_fast_as::<false>(tol, band, wk) }
        })
    }

    fn solve_fast_as<const BAND: bool>(&self, tol: f64, band: usize, wk: &mut LpWork) -> Option<(Vec<f64>, usize, Vec<f64>)> {
        let (m, np, nn, n3) = (self.rows.len(), self.pairs.len(), 3 * self.n + 2, 3 * self.n);
        let st = if BAND { band + 3 } else { nn };
        let edge = (nn - 2) * (band + 4);
        let at = |r: usize, c: usize| if BAND && c >= nn - 2 { edge + 2 * r + c + 2 - nn } else { r * st + c };

        wk.bl.clear();
        wk.u.clear();
        wk.rhs.clear();
        for (k, r) in self.rows.iter().enumerate() {
            match wk.bl.last_mut() {
                Some(b) if b.i == r.i && b.p == r.p => b.b = k + 1,
                _ => wk.bl.push(Bl { i: r.i, p: r.p, a: k, b: k + 1 }),
            }
            wk.u.push([r.g[0], r.g[1], r.g[2], r.w, r.s, r.l[0], r.l[1], 0.0]);
            wk.rhs.push(r.b);
        }

        wk.xg.clear(); wk.xg.resize(nn, 0.0);
        wk.xl.clear(); wk.xl.resize(np, [0.0; 2]);
        let sl0 = self.rows.iter().filter(|r| r.s != 0.0).map(|r| -r.b).fold(0.0, f64::max) + 0.1;
        wk.xg[nn - 1] = sl0;
        let l1 = if BAND { 0.5 } else { 0.05 };
        wk.s.clear();
        let mut sum_s = 0.0f64;
        for r in &self.rows {
            let sv = (r.b - r.s * sl0).max(l1);
            wk.s.push(sv);
            sum_s += -r.s / sv;
        }
        let mu0 = self.q[nn - 1] / sum_s.max(1e-9);
        wk.z.clear();
        for &sv in &wk.s { wk.z.push(mu0 / sv); }

        wk.ax.resize(m, 0.0); wk.adx.resize(m, 0.0);
        wk.tm.resize(m, 0.0); wk.d.resize(m, 0.0);
        wk.rp.resize(m, 0.0); wk.ds.resize(m, 0.0);
        wk.dz.resize(m, 0.0); wk.rc.resize(m, 0.0);
        let h_len = if BAND { edge + 2 * nn } else { nn * nn };
        wk.h.resize(h_len, 0.0);
        wk.gl.resize(np, [[0.0; 2]; 8]);
        wk.ll.resize(np, [0.0; 3]);
        wk.atz_g.resize(nn, 0.0); wk.atz_l.resize(np, [0.0; 2]);
        wk.rd_g.resize(nn, 0.0); wk.rd_l.resize(np, [0.0; 2]);
        wk.dxg.resize(nn, 0.0); wk.dxl.resize(np, [0.0; 2]);
        wk.u_buf.resize(np, [0.0; 2]);

        let (iw, is) = (nn - 2, nn - 1);
        for it in 0..50 {
            ax_slices(&wk.bl, &wk.u, n3, &wk.xg, &wk.xl, &mut wk.ax[..m]);
            let mut pinf = 0.0f64;
            for k in 0..m {
                let rv = wk.rhs[k] - wk.ax[k] - wk.s[k];
                wk.rp[k] = rv;
                let av = rv.abs();
                if av > pinf { pinf = av; }
            }
            let mu = dot(&wk.s[..m], &wk.z[..m]) / m as f64;
            atz_slices(&wk.bl, &wk.u, n3, &wk.z[..m], &mut wk.atz_g[..nn], &mut wk.atz_l[..np]);
            let mut dinf = 0.0f64;
            for c in 0..nn {
                let v = -self.q[c] - wk.atz_g[c];
                wk.rd_g[c] = v;
                let av = v.abs();
                if av > dinf { dinf = av; }
            }
            for p in 0..np {
                let v0 = -wk.atz_l[p][0];
                let v1 = -wk.atz_l[p][1];
                wk.rd_l[p] = [v0, v1];
                let av = v0.abs().max(v1.abs());
                if av > dinf { dinf = av; }
            }
            if !mu.is_finite() { return None; }
            if mu * m as f64 <= tol && pinf <= 1e-6 && dinf <= 1e-4 {
                return Some((wk.xg[..nn].to_vec(), it, wk.z[..m].to_vec()));
            }

            wk.h[..h_len].fill(0.0);
            wk.gl[..np].fill([[0.0; 2]; 8]);
            wk.ll[..np].fill([1e-10, 0.0, 1e-10]);
            for k in 0..m { wk.d[k] = wk.z[k] / wk.s[k]; }
            for b in &wk.bl {
                accum_gram(b, &wk.u, &wk.d[..m], &self.pairs, iw, is, at, &mut wk.h[..h_len], &mut wk.gl[..np], &mut wk.ll[..np]);
            }
            for p in 0..np {
                let [a, b, c] = wk.ll[p];
                let det = a * c - b * b;
                if !(det > 0.0) { return None; }
                let inv = [c / det, -b / det, a / det];
                wk.ll[p] = inv;
                let (i, j) = (3 * self.pairs[p].0 as usize, 3 * self.pairs[p].1 as usize);
                let ix = [i, i + 1, i + 2, j, j + 1, j + 2, iw, is];
                let glp = &wk.gl[p];
                for u in 0..8 {
                    let f0 = glp[u][0] * inv[0] + glp[u][1] * inv[1];
                    let f1 = glp[u][0] * inv[1] + glp[u][1] * inv[2];
                    let ixu = ix[u];
                    for v in 0..8 {
                        if ix[v] >= ixu { wk.h[at(ixu, ix[v])] -= f0 * glp[v][0] + f1 * glp[v][1]; }
                    }
                }
            }
            if !(if BAND { cholesky_band(&mut wk.h[..h_len], nn, band) } else { cholesky(&mut wk.h[..h_len], nn) }) {
                return None;
            }
            let mut al = (0.0, 0.0);
            for pass in 0..2 {
                if pass == 0 {
                    for k in 0..m { wk.rc[k] = -wk.s[k] * wk.z[k]; }
                } else {
                    let mut t = [0.0; 4];
                    for k in 0..m / 4 {
                        for c in 0..4 {
                            let k = 4 * k + c;
                            t[c] += (wk.s[k] + al.0 * wk.ds[k]) * (wk.z[k] + al.1 * wk.dz[k]);
                        }
                    }
                    for k in m / 4 * 4..m { t[0] += (wk.s[k] + al.0 * wk.ds[k]) * (wk.z[k] + al.1 * wk.dz[k]); }
                    let aff = t.iter().sum::<f64>() / m as f64;
                    let sg = (aff / mu).powi(3) * mu;
                    for k in 0..m { wk.rc[k] = sg - wk.s[k] * wk.z[k] - wk.ds[k] * wk.dz[k]; }
                }
                for k in 0..m {
                    wk.rc[k] /= wk.s[k];
                    wk.tm[k] = wk.rc[k] - wk.d[k] * wk.rp[k];
                }
                atz_slices(&wk.bl, &wk.u, n3, &wk.tm[..m], &mut wk.atz_g[..nn], &mut wk.atz_l[..np]);
                for c in 0..nn { wk.dxg[c] = wk.rd_g[c] - wk.atz_g[c]; }
                for p in 0..np {
                    let rl0 = wk.rd_l[p][0] - wk.atz_l[p][0];
                    let rl1 = wk.rd_l[p][1] - wk.atz_l[p][1];
                    let inv = wk.ll[p];
                    let u0 = inv[0] * rl0 + inv[1] * rl1;
                    let u1 = inv[1] * rl0 + inv[2] * rl1;
                    wk.u_buf[p] = [u0, u1];
                    let (i, j) = (3 * self.pairs[p].0 as usize, 3 * self.pairs[p].1 as usize);
                    let ix = [i, i + 1, i + 2, j, j + 1, j + 2, iw, is];
                    let glp = &wk.gl[p];
                    for c in 0..8 { wk.dxg[ix[c]] -= glp[c][0] * u0 + glp[c][1] * u1; }
                }
                if BAND { back_band(&wk.h[..h_len], nn, band, &mut wk.dxg[..nn]) }
                else { back(&wk.h[..h_len], nn, &mut wk.dxg[..nn]) }
                for p in 0..np {
                    let (i, j) = (3 * self.pairs[p].0 as usize, 3 * self.pairs[p].1 as usize);
                    let ix = [i, i + 1, i + 2, j, j + 1, j + 2, iw, is];
                    let glp = &wk.gl[p];
                    let mut v0 = 0.0; let mut v1 = 0.0;
                    for c in 0..8 {
                        let g = wk.dxg[ix[c]];
                        v0 += glp[c][0] * g;
                        v1 += glp[c][1] * g;
                    }
                    let inv = wk.ll[p];
                    wk.dxl[p] = [wk.u_buf[p][0] - inv[0] * v0 - inv[1] * v1, wk.u_buf[p][1] - inv[1] * v0 - inv[2] * v1];
                }
                ax_slices(&wk.bl, &wk.u, n3, &wk.dxg[..nn], &wk.dxl[..np], &mut wk.adx[..m]);
                for k in 0..m {
                    wk.ds[k] = wk.rp[k] - wk.adx[k];
                    wk.dz[k] = wk.rc[k] - wk.d[k] * wk.ds[k];
                }
                al = (max_step(&wk.s[..m], &wk.ds[..m]), max_step(&wk.z[..m], &wk.dz[..m]));
            }
            let (ap, ad) = ((0.995 * al.0).min(1.0), (0.995 * al.1).min(1.0));
            for c in 0..nn { wk.xg[c] += ap * wk.dxg[c]; }
            for p in 0..np { wk.xl[p][0] += ap * wk.dxl[p][0]; wk.xl[p][1] += ap * wk.dxl[p][1]; }
            for k in 0..m {
                wk.s[k] = (wk.s[k] + ap * wk.ds[k]).max(1e-14);
                wk.z[k] = (wk.z[k] + ad * wk.dz[k]).max(1e-14);
            }
        }
        None
    }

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

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn solve_fast_matches_solve_exact() {
        for n in [4usize, 24usize] {
            let mut pairs = vec![];
            let mut rows = vec![];
            for i in 0..(n - 1) {
                let p = pairs.len() as u32;
                pairs.push((i as u32, (i + 1) as u32));
                rows.push(Row { i: i as u32, p, g: [1.0, 0.2, 0.1], w: 0.0, s: -1.0, l: [0.05, -1.0], b: 1.5 });
                rows.push(Row { i: (i + 1) as u32, p, g: [-1.0, -0.2, -0.1], w: -0.2, s: -1.0, l: [-0.05, 1.0], b: 1.5 });
                rows.push(Row { i: NONE, p, g: [0.0; 3], w: 0.0, s: 0.0, l: [1.0, 0.0], b: 10.0 });
                rows.push(Row { i: NONE, p, g: [0.0; 3], w: 0.0, s: 0.0, l: [-1.0, 0.0], b: 10.0 });
            }
            for i in 0..n {
                for c in 0..3 {
                    let mut g1 = [0.0; 3]; g1[c] = 1.0;
                    let mut g2 = [0.0; 3]; g2[c] = -1.0;
                    rows.push(Row { i: i as u32, p: NONE, g: g1, w: 0.0, s: 0.0, l: [0.0; 2], b: 2.0 });
                    rows.push(Row { i: i as u32, p: NONE, g: g2, w: 0.0, s: 0.0, l: [0.0; 2], b: 2.0 });
                }
            }
            rows.push(Row { i: NONE, p: NONE, g: [0.0; 3], w: 1.0, s: 0.0, l: [0.0; 2], b: 0.0 });
            rows.push(Row { i: NONE, p: NONE, g: [0.0; 3], w: -1.0, s: 0.0, l: [0.0; 2], b: 5.0 });
            rows.push(Row { i: NONE, p: NONE, g: [0.0; 3], w: 0.0, s: -1.0, l: [0.0; 2], b: 0.0 });
            let mut q = vec![0.0; 3 * n + 2];
            q[3 * n] = 1.0;
            q[3 * n + 1] = 1000.0;
            let lp = Lp { n, pairs, rows, q };
            let (x1, it1, z1) = lp.solve(1e-5).unwrap();
            let (x2, it2, z2) = lp.solve_fast(1e-5).unwrap();
            assert_eq!(it1, it2);
            for (a, b) in x1.iter().zip(&x2) { assert!((a - b).abs() < 1e-11, "x diff {a} vs {b}"); }
            for (a, b) in z1.iter().zip(&z2) { assert!((a - b).abs() < 1e-9, "z diff {a} vs {b}"); }
        }
    }
}
