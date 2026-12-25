//! Simultaneous compaction of a periodic block: all pieces and the period move together (after Li & Milenkovic 1995, extended with
//! rotation). Sequential LP; every pair of nearby convex parts keeps a separating line whose angle and offset are variables too.
#![allow(dead_code)]
use crate::block::Block;
use crate::compact::{Shape, bbox, dot, far, pose, sep};
use crate::fix::{self, Pose, Tab};
use crate::inst::{Inst, SEP};
use clarabel::algebra::CscMatrix;
use clarabel::solver::{DefaultSettings, DefaultSolver, IPSolver, SolverStatus, SupportedConeT::NonnegativeConeT};
use jagua_rs::Instant;
use jagua_rs::geometry::DTransformation;

type P2 = [f64; 2];
/// The collision shapes already contain the required gap; this only absorbs f32 rounding
const GAP: f64 = 0.01;

fn apart() -> f64 { std::env::var("APART").ok().and_then(|v| v.parse().ok()).unwrap_or(1.5) }
fn rmul() -> f64 { std::env::var("RMUL").ok().and_then(|v| v.parse().ok()).unwrap_or(1.5) }
fn ltol() -> f64 { std::env::var("LTOL").ok().and_then(|v| v.parse().ok()).unwrap_or(1e-5) }

#[derive(Clone)]
struct State { c: Vec<P2>, th: Vec<f64>, w: f64, /** walls of the finite fabric */ x: (f64, f64) }
struct Pair { i: usize, j: usize, k: f64, a: Vec<P2>, b: Vec<P2>, d: f64, n: P2, o: P2 }

/// `len`: Some(x limits) for the finite fabric, None for a periodic block
struct Ctx<'a> { inst: &'a Inst, id: Vec<usize>, sh: &'a [Shape], /** every piece keeps its angle of 0 or 180 degrees: +1 or -1 */ fix: Option<(&'a Tab, Vec<f64>)>, lo: f64, hi: f64, /** finite fabric */ len: bool, /** the left / right wall may move */ walls: (bool, bool), /** the first `froz` pieces stay where they are */ froz: usize, /** one line for pieces whose convex hulls are apart by more than this */ apart: f64 }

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
    /// Pairs of convex parts within `reach` when all angles are fixed: pieces i and j, distance, normal from i to j
    fn near(&self, (tab, sg): &(&Tab, Vec<f64>), s: &State, reach: f64, f: &mut impl FnMut(usize, usize, f64, P2)) {
        let t = sparrow::prof::now();
        let ps: Vec<Pose> = self.id.iter().enumerate().map(|(x, i)| (*i, s.c[x], sg[x])).collect();
        let bb: Vec<[f64; 4]> = ps.iter().map(|p| tab.bbox(p)).collect();
        for i in 0..ps.len() { for j in self.froz.max(i + 1)..ps.len() {
            if !far(&bb[i], &bb[j], 0.0, reach) { tab.near(&ps[i], &ps[j], reach, self.apart, &mut |d, n| f(i, j, d, n)); }
        } }
        sparrow::prof::add(19, t);
    }
    /// The programme of `step_fix` and the number of every piece in it
    fn lp_fix(&self, fx: &(&Tab, Vec<f64>), s: &State, tr: f64, shrink: bool) -> (fix::Lp, Vec<u32>) {
        let (n, left) = (self.id.len(), self.walls.0);
        let nf = n - self.froz;
        let reach = if self.apart < f64::MAX { rmul() } else { 4.0 } * tr + 1.0;
        let mut ord: Vec<usize> = (self.froz..n).collect(); // from left to right: neighbours get close numbers
        ord.sort_by(|a, b| s.c[*a][0].total_cmp(&s.c[*b][0]));
        let mut ix = vec![crate::lp::NONE; n];
        for (x, i) in ord.iter().enumerate() { ix[*i] = x as u32; }
        let mut lp = fix::Lp::new(nf, 24 * n);
        self.near(fx, s, reach, &mut |i, j, d, m| {
            let g = if i < self.froz { [0.0; 2] } else { m };
            lp.add(ix[i], g, ix[j], [-m[0], -m[1]], 0.0, -2.0, d - GAP);
        });
        for &i in &ord {
            let (x, b) = (ix[i], fx.0.bbox(&(self.id[i], s.c[i], fx.1[i])));
            if b[0] < s.x.0 + reach { lp.one(x, [-1.0, 0.0], if left { 1.0 } else { 0.0 }, -1.0, b[0] - s.x.0); }
            if b[2] > s.x.1 - reach { lp.one(x, [1.0, 0.0], if left { 0.0 } else { -1.0 }, -1.0, s.x.1 - b[2]); }
            if b[1] < self.lo + reach { lp.one(x, [0.0, -1.0], 0.0, -1.0, b[1] - self.lo); }
            if b[3] > self.hi - reach { lp.one(x, [0.0, 1.0], 0.0, -1.0, self.hi - b[3]); }
            for g in [[1.0, 0.0], [-1.0, 0.0], [0.0, 1.0], [0.0, -1.0]] { lp.one(x, g, 0.0, 0.0, tr); }
        }
        let (more, less) = (if shrink { 0.0 } else { 4.0 * tr }, 4.0 * tr); // the wall moves out or in by at most this
        lp.one(crate::lp::NONE, [0.0; 2], 1.0, 0.0, if left { less } else { more });
        lp.one(crate::lp::NONE, [0.0; 2], -1.0, 0.0, if left { more } else { less });
        lp.one(crate::lp::NONE, [0.0; 2], 0.0, -1.0, 0.0);
        if left { lp.q[2 * nf] = -1.0; }
        (lp, ix)
    }
    /// `step` for fixed angles and one moving wall: the same optimum from two variables per piece and one row per pair of parts
    fn step_fix(&self, fx: &(&Tab, Vec<f64>), s: &State, tr: f64, shrink: bool) -> Option<State> {
        let (n, left) = (self.id.len(), self.walls.0);
        let nf = n - self.froz;
        let (lp, ix) = self.lp_fix(fx, s, tr, shrink);
        let c = sparrow::prof::now();
        let y = lp.solve((1e-3 * tr).clamp(1e-5, 1e-3));
        sparrow::prof::add(18, c);
        if std::env::var("LPT").is_ok() { eprintln!("FIX tr {tr:.2} free pieces {nf} rows {} {:?}", lp.rows.len(), y.as_ref().map(|y| (y.1, y.0[2 * nf], y.0[2 * nf + 1]))); }
        let x = y?.0;
        let g = |i: usize, c: usize| if i < self.froz { 0.0 } else { x[2 * ix[i] as usize + c] };
        let w = x[2 * nf];
        Some(State { c: (0..n).map(|i| [s.c[i][0] + g(i, 0), s.c[i][1] + g(i, 1)]).collect(), th: s.th.clone(), w: s.w, x: if left { (s.x.0 + w, s.x.1) } else { (s.x.0, s.x.1 + w) } })
    }
    fn viol(&self, s: &State) -> f64 {
        if let Some(fx) = &self.fix {
            let mut v = 0.0f64;
            self.near(fx, s, 0.5, &mut |_, _, d, _| v = v.max(GAP - d));
            return (self.froz..self.id.len()).map(|i| { let b = fx.0.bbox(&(self.id[i], s.c[i], fx.1[i])); (self.lo - b[1]).max(b[3] - self.hi).max(s.x.0 - b[0]).max(b[2] - s.x.1) }).fold(v, f64::max);
        }
        let p = self.pairs(s, 0.5).iter().map(|p| GAP - p.d).fold(0.0, f64::max);
        (self.froz..self.id.len()).map(|i| { let b = bbox(&pose(&self.sh[self.id[i]].hull, s.c[i], s.th[i])); (self.lo - b[1]).max(b[3] - self.hi).max(if self.len { (s.x.0 - b[0]).max(b[2] - s.x.1) } else { f64::MIN }) }).fold(p, f64::max)
    }
    /// One LP step inside a trust region of `tr` mm
    fn step(&self, s: &State, tr: f64, shrink: bool) -> Option<State> {
        if let (Some(fx), true) = (&self.fix, self.walls.0 != self.walls.1) { return self.step_fix(fx, s, tr, shrink); }
        let t0 = Instant::now();
        let n = self.id.len();
        let reach = if self.apart < f64::MAX { rmul() } else { 4.0 } * tr + 1.0;
        let pairs = self.pairs(s, reach);
        let free = self.inst.rots.is_empty();
        let (vw, sl) = (3 * n, 3 * n + 1);
        let nv = 3 * n + 2 + 2 * pairs.len() + 1;
        let vl = nv - 1; // left wall; the right wall uses `vw`
        // one moving wall: the purpose-built solver, over the free pieces only (its single length variable is the wall that moves)
        let own = self.len && self.walls.0 != self.walls.1 && std::env::var("CLARABEL").is_err();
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
            let c = sparrow::prof::now();
            let y = lp.solve((1e-3 * tr).clamp(1e-5, 1e-3));
            sparrow::prof::add(18, c);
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
    let h = SEP as f64 / 2.0 + 0.01;
    let s = State { c: pls.iter().map(|p| { let t = p.1.translation(); [t.0 as f64, t.1 as f64] }).collect(), th: pls.iter().map(|p| p.1.rotation() as f64).collect(), w: w as f64, x: len.unwrap_or((0.0, 0.0)) };
    (Ctx { inst, id: pls.iter().map(|p| p.0).collect(), sh: &inst.tab(false).sh, fix: crate::compact::fixed(inst, pls).filter(|_| len.is_some()).map(|g| (inst.tab(false), g)), lo: h, hi: inst.w - 0.02 - h, len: len.is_some(), walls: (false, false), froz: 0, apart: f64::MAX }, s)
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

/// Shortens one end of a finite layout of length `l`: its pieces and its wall (`left` or right) move together, the first `froz` pieces are fixed.
/// Same order of pieces; returns how far the wall moved.
pub fn shorten(inst: &Inst, pls: &[crate::inst::Pl], l: f32, froz: usize, left: bool, tr0: f64, max_it: usize, stop: &dyn Fn() -> bool) -> (Vec<crate::inst::Pl>, f32) {
    let h = SEP as f64 / 2.0 + 0.01;
    let (mut ctx, mut s) = ctx(inst, pls, 1e7, Some((h, l as f64 - h)));
    ctx.walls = (left, !left); ctx.froz = froz; ctx.apart = apart();
    let len = |s: &State| s.x.1 - s.x.0;
    let (l0, t0, mut tr, mut it) = (len(&s), Instant::now(), tr0, 0);
    while tr > 0.05 && it < max_it && !stop() {
        it += 1;
        let Some(mut c) = ctx.step(&s, tr, true) else { tr /= 3.0; continue };
        let mut v = ctx.viol(&c);
        for _ in 0..3 {
            if v < 2e-3 { break; }
            let Some(c2) = ctx.step(&c, (2.0 * v).max(0.02), false) else { break };
            c = c2; v = ctx.viol(&c);
        }
        if v < 2e-3 && len(&c) < len(&s) - 1e-3 { if len(&s) - len(&c) < 0.1 * tr { tr /= 2.0; } s = c; } else { tr /= 3.0; }
    }
    if std::env::var("CMPLOG").is_ok() { eprintln!("SHORTEN pieces {} by {:.2} in {it} steps {:.2}s", pls.len(), l0 - len(&s), t0.elapsed().as_secs_f32()); }
    if len(&s) >= l0 - 1e-3 { return (pls.to_vec(), 0.0); }
    (ctx.id.iter().enumerate().map(|(x, i)| (*i, DTransformation::new(s.th[x] as f32, (s.c[x][0] as f32, s.c[x][1] as f32)))).collect(), (l0 - len(&s)) as f32)
}

/// How much of the force that keeps the wall of a compacted end from moving goes through each free piece (0 = none). The end cannot get shorter
/// as long as the pieces that carry force stay where they are. None when the pieces turn freely.
pub fn forces(inst: &Inst, pls: &[crate::inst::Pl], l: f32, froz: usize, left: bool) -> Option<Vec<f64>> {
    let h = SEP as f64 / 2.0 + 0.01;
    let (mut ctx, s) = ctx(inst, pls, 1e7, Some((h, l as f64 - h)));
    ctx.walls = (left, !left); ctx.froz = froz; ctx.apart = apart();
    let (lp, ix) = ctx.lp_fix(ctx.fix.as_ref()?, &s, 0.5, true);
    let f = lp.load(&lp.solve_dual(1e-4)?.2);
    Some((froz..pls.len()).map(|i| f[ix[i] as usize]).collect())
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
    use crate::fix::tests::{inst, layout};
    use rand::{SeedableRng, rngs::SmallRng};
    /// One end of the fabric: the same optimum with the programme for fixed angles as with the general one
    #[test]
    fn fixed_angles() {
        let t = inst("real100/real_000.json");
        let mut rng = SmallRng::seed_from_u64(5);
        for (left, froz, jit) in [(false, 0, 3.0), (true, 0, 3.0), (false, 4, 0.4), (true, 4, 0.4)] {
            let (p, w) = layout(&t, &mut rng, jit);
            let (mut c, mut s) = ctx(&t, &p, 1e7, Some((1.0, w + 5.0)));
            c.walls = (left, !left); c.froz = froz; c.apart = apart();
            for (tr, shrink) in [(8.0, true); 30].into_iter().chain([(2.0, false), (2.0, true), (0.5, true), (0.1, true)]) {
                let (v, a) = (c.viol(&s), c.step(&s, tr, shrink).unwrap());
                let va = c.viol(&a);
                let f = c.fix.take();
                assert!(f.is_some());
                let (u, b) = (c.viol(&s), c.step(&s, tr, shrink).unwrap());
                let vb = c.viol(&b);
                c.fix = f;
                assert!((u - v).abs() < 1e-3);
                assert!(va < vb + 0.02 && (vb > 0.02 || (a.x.0 - b.x.0).abs() + (a.x.1 - b.x.1).abs() < 0.02));
                assert!((0..froz).all(|i| a.c[i] == s.c[i]));
                s = a;
            }
        }
    }
    /// Taking out a piece without force does not let the wall move, taking out some piece with force does
    #[test]
    fn force() {
        let t = inst("real100/real_000.json");
        let mut rng = SmallRng::seed_from_u64(6);
        let (mut none, mut most) = (0, 0.0f32);
        for left in [false, true] {
            let (p, w) = layout(&t, &mut rng, 0.4);
            let (mut p, mut l) = (p, (w + 10.0) as f32);
            let sh = |v: Vec<crate::inst::Pl>, d: f32| -> Vec<crate::inst::Pl> { v.into_iter().map(|q| { let (x, y) = q.1.translation(); (q.0, DTransformation::new(q.1.rotation(), (x + d, y))) }).collect() };
            for (tr, it) in [(8.0, 60), (1.0, 30), (0.2, 30)] { let (q, d) = shorten(&t, &p, l, 0, left, tr, it, &|| false); p = if left { sh(q, -d) } else { q }; l -= d; }
            let f = forces(&t, &p, l, 0, left).unwrap();
            assert!(f.iter().cloned().fold(0.0, f64::max) > 0.2);
            for i in 0..p.len() {
                let mut q = p.clone(); q.remove(i);
                let d = shorten(&t, &q, l, 0, left, 0.2, 4, &|| false).1;
                if f[i] < 1e-3 { none += 1; assert!(d < 0.1, "piece {i} carries {:.5} but the end gets {d} shorter without it", f[i]); } else { most = most.max(d); }
            }
        }
        assert!(none > 5 && most > 0.3, "{none} pieces without force, best gain {most}");
    }
}
