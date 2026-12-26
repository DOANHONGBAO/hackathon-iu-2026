import re
p='src/compact.rs'; s=open(p,encoding='utf8').read()
s=s.replace('''fn ctx<'a>(''','''impl Ctx<'_> {
    /// Translation-only LP step (fixed rotations): with the angle of every separating line fixed the constraints are exact, one row per
    /// pair of convex parts, so a step is ~50x cheaper than `step` and never needs a repair
    fn step_t(&self, s: &State, tr: f64) -> Option<State> {
        let n = self.id.len();
        let (vw, sl) = (2 * n, 2 * n + 1);
        let reach = 4.0 * tr + 1.0;
        let (mut ri, mut ci, mut va, mut b) = (vec![], vec![], vec![], vec![]);
        let mut add = |co: &[(usize, f64)], rhs: f64, slack: bool| {
            for &(c, v) in co { if v != 0.0 { ri.push(b.len()); ci.push(c); va.push(v); } }
            if slack { ri.push(b.len()); ci.push(sl); va.push(-1.0); }
            b.push(rhs);
        };
        let ps = self.pairs(s, reach);
        // per pair of pieces and direction only the tightest row matters
        let mut rows: std::collections::HashMap<(usize, usize, i64, i64), (f64, P2)> = Default::default();
        for p in &ps {
            let e = rows.entry((p.i, p.j, p.k as i64, (p.n[1].atan2(p.n[0]) * 1e7) as i64)).or_insert((p.d, p.n));
            if p.d < e.0 { *e = (p.d, p.n); }
        }
        let mut rows: Vec<_> = rows.into_iter().collect();
        rows.sort_by_key(|r| r.0);
        for ((i, j, k, _), (d, m)) in rows {
            // d + m . (dj - di + k dw) >= GAP
            if i == j { add(&[(vw, -(k as f64) * m[0])], d - GAP, true); }
            else { add(&[(2 * i, m[0]), (2 * i + 1, m[1]), (2 * j, -m[0]), (2 * j + 1, -m[1]), (vw, -(k as f64) * m[0])], d - GAP, true); }
        }
        for i in 0..n {
            let bb = bbox(&pose(&self.sh[self.id[i]].hull, s.c[i], s.th[i]));
            if bb[1] < self.lo + reach { add(&[(2 * i + 1, -1.0)], bb[1] - self.lo, true); }
            if bb[3] > self.hi - reach { add(&[(2 * i + 1, 1.0)], self.hi - bb[3], true); }
            for c in 0..2 { add(&[(2 * i + c, 1.0)], tr, false); add(&[(2 * i + c, -1.0)], tr, false); }
        }
        add(&[(vw, 1.0)], 0.0, false);
        add(&[(vw, -1.0)], tr.min((s.w - self.inst.min_w as f64).max(0.0)), false);
        add(&[(sl, -1.0)], 0.0, false);
        let (m, nv) = (b.len(), 2 * n + 2);
        let a = CscMatrix::new_from_triplets(m, nv, ri, ci, va);
        let mut q = vec![0.0; nv]; q[vw] = 1.0; q[sl] = 1000.0;
        let set = DefaultSettings { verbose: false, max_iter: 60, tol_gap_abs: 1e-5, tol_gap_rel: 1e-5, tol_feas: 1e-7, ..Default::default() };
        let mut lp = DefaultSolver::new(&CscMatrix::zeros((nv, nv)), &q, &a, &b, &[NonnegativeConeT(m)], set).ok()?;
        lp.solve();
        if !matches!(lp.solution.status, SolverStatus::Solved | SolverStatus::AlmostSolved) { return None; }
        let x = &lp.solution.x;
        Some(State { c: (0..n).map(|i| [s.c[i][0] + x[2 * i], s.c[i][1] + x[2 * i + 1]]).collect(), th: s.th.clone(), w: s.w + x[vw] })
    }
}

/// Fast compaction for fixed rotations; never returns a longer block than `b`
pub fn compact_t(inst: &Inst, b: &Block, deadline: Instant) -> Block {
    let (ctx, mut s) = ctx(inst, &b.pls, b.w, None);
    let (w0, t0, mut tr, mut it, mut small) = (s.w, Instant::now(), 12.0f64, 0, 0);
    while Instant::now() < deadline && tr > 0.05 && it < 60 {
        it += 1;
        let Some(c) = ctx.step_t(&s, tr) else { tr /= 3.0; continue };
        let v = ctx.viol(&c);
        if v >= 2e-3 || c.w > s.w - 1e-4 { tr /= 4.0; if v < 2e-3 && c.w <= s.w + 1e-6 { s = c; } continue; }
        if s.w - c.w < 0.03 { small += 1; } else { small = 0; }
        s = c;
        if small >= 3 { break; }
    }
    if std::env::var("CMPLOG").is_ok() { eprintln!("COMPACT_T k{} density {:.3} -> {:.3} in {it} steps {:.2}s", b.k, b.density(inst) * 100.0, b.density(inst) * 100.0 * w0 / s.w, t0.elapsed().as_secs_f32()); }
    if s.w >= w0 - 1e-4 { return b.clone(); }
    let w = s.w as f32;
    Block { k: b.k, w, pls: ctx.id.iter().enumerate().map(|(x, i)| (*i, DTransformation::new(b.pls[x].1.rotation(), ((s.c[x][0] as f32).rem_euclid(w), s.c[x][1] as f32)))).collect() }
}

fn ctx<'a>(''',1)
open(p,'w',encoding='utf8').write(s)
p='src/main.rs'; s=open(p,encoding='utf8').read()
s=s.replace('''                let b = if std::env::args().any(|a| a == "--compact")''','''                if std::env::var("CMPCMP").is_ok() { // dev: old against fast compaction from the same block
                    let far = || Instant::now() + Duration::from_secs(60);
                    let _ = compact::compact(&inst, &b, far()); let f = compact::compact_t(&inst, &b, far()); let _ = compact::compact(&inst, &f, far());
                }
                let b = if std::env::args().any(|a| a == "--compact")''',1)
open(p,'w',encoding='utf8').write(s)
