s=open('src/ends.rs',encoding='utf8').read()
s=s.replace('''            _ => anyhow::bail!("method"),''','''            "caps" => caps(&inst, &blocks, n, th, sd, dl, true)?.map(|(p, _)| p),
            _ => anyhow::bail!("method"),''')
s=s.replace("use std::time::Duration;","use jagua_rs::probs::spp::entities::{SPPlacement, SPProblem, SPSolution};\nuse rand::rngs::Xoshiro256PlusPlus;\nuse rand::{RngExt, SeedableRng};\nuse sparrow::config::DEFAULT_SPARROW_CONFIG;\nuse sparrow::optimizer::explore::disrupt_solution;\nuse sparrow::optimizer::separator::Separator;\nuse sparrow::util::listener::DummySolListener;\nuse std::sync::atomic::{AtomicBool, Ordering::Relaxed};\nuse std::time::Duration;",1)
s+='''
/// Two fabric ends joined by one untouched period of the pattern (the first `f` pieces). The full fabric follows by repeating that period.
#[derive(Clone)]
pub struct Caps { pls: Vec<Pl>, f: usize, l: f32, /** sets in the short fabric */ n: usize }

struct Term<'a>(Instant, &'a AtomicBool);
impl sparrow::util::terminator::Terminator for Term<'_> {
    fn kill(&self) -> bool { Instant::now() > self.0 || self.1.load(Relaxed) }
    fn new_timeout(&mut self, _: Duration) {}
    fn timeout_at(&self) -> Option<Instant> { Some(self.0) }
}

fn shift(p: &Pl, dx: f32) -> Pl { let (x, y) = p.1.translation(); (p.0, DTransformation::new(p.1.rotation(), (x + dx, y))) }

/// Cut the endless pattern along the piece outlines: for a cut position the shortest fabric that holds `n` complete sets.
/// Returns (length, cut) sorted by length.
fn cuts(inst: &Inst, b: &Block, n: usize) -> Vec<(f32, f32)> {
    let h = crate::inst::SEP / 2.0 + 0.01;
    let ex: Vec<(f32, f32)> = b.pls.iter().map(|p| ext(inst, p)).collect();
    let mut r: Vec<(f32, f32)> = ex.iter().map(|e| e.0.rem_euclid(b.w)).map(|x0| { // the best cuts touch the left side of a piece
        let mut v: Vec<Vec<f32>> = vec![vec![]; inst.pieces.len()]; // right sides of the copies behind the cut
        for (p, e) in b.pls.iter().zip(&ex) {
            let a = x0 - 1e-3 + (e.0 - x0 + 1e-3).rem_euclid(b.w) + e.1 - e.0;
            for j in 0..=(n / b.k + 2) { v[p.0].push(a + j as f32 * b.w); }
        }
        let x1 = v.iter_mut().zip(&inst.pieces).filter(|(_, p)| p.qty > 0).map(|(v, p)| { v.sort_by(f32::total_cmp); v[p.qty * n - 1] }).fold(f32::MIN, f32::max);
        (x1 - x0 + 2.0 * h, x0)
    }).collect();
    r.sort_by(|a, b| a.0.total_cmp(&b.0));
    r
}

/// x-extent of a piece
fn ext(inst: &Inst, p: &Pl) -> (f32, f32) {
    let (s, c) = p.1.rotation().sin_cos(); let x = p.1.translation().0;
    inst.items[p.0].shape_cd().vertices().iter().map(|v| v.0 * c - v.1 * s + x).fold((f32::MAX, f32::MIN), |(a, b), x| (a.min(x), b.max(x)))
}

/// Feasible start: `n` sets of the pattern behind the cut `x0`; surplus pieces are taken from the ends
fn cut_out(inst: &Inst, b: &Block, n: usize, l: f32, x0: f32, rng: &mut Xoshiro256PlusPlus) -> Caps {
    let h = crate::inst::SEP / 2.0 + 0.01;
    let mut v: Vec<Pl> = vec![];
    for p in &b.pls { for j in -2..=(n / b.k) as i32 + 3 {
        let q = shift(p, j as f32 * b.w - x0 + h);
        let e = ext(inst, &q);
        if e.0 >= h - 2e-3 && e.1 <= l - h + 2e-3 { v.push(q); }
    } }
    for t in 0..inst.pieces.len() {
        let have = v.iter().filter(|p| p.0 == t).count();
        for _ in inst.pieces[t].qty * n..have { // the copy closest to an end leaves
            let bias = rng.random_range(-0.3..0.3) * b.w;
            let i = (0..v.len()).filter(|i| v[*i].0 == t).min_by(|i, j| { let f = |i: usize| { let e = ext(inst, &v[i]); (e.0 + bias).min(l - e.1) }; f(*i).total_cmp(&f(*j)) }).unwrap();
            v.swap_remove(i);
        }
    }
    let c = (l - b.w) / 2.0;
    let mid = |p: &Pl| { let x = p.1.translation().0; x >= c && x < c + b.w };
    let (mut a, z): (Vec<Pl>, Vec<Pl>) = v.into_iter().partition(mid);
    let f = a.len();
    a.extend(z);
    Caps { pls: a, f, l, n }
}

/// Repeat the frozen period `j` more times
fn expand(b: &Block, c: &Caps, j: usize) -> Vec<Pl> {
    if j == 0 { return c.pls.clone(); }
    let m = c.pls[..c.f].iter().map(|p| p.1.translation().0).fold((f32::MAX, f32::MIN), |(a, b), x| (a.min(x), b.max(x)));
    let m = (m.0 + m.1) / 2.0;
    let mut out = vec![];
    for i in 0..=j { out.extend(c.pls[..c.f].iter().map(|p| shift(p, i as f32 * b.w))); }
    out.extend(c.pls[c.f..].iter().map(|p| shift(p, if p.1.translation().0 > m { j as f32 * b.w } else { 0.0 })));
    out
}

fn sep_for(inst: &Inst, c: &Caps, l: f32, pls: &[Pl], rng: &mut Xoshiro256PlusPlus) -> Result<Separator> {
    let mut prob = SPProblem::new(inst.sp(c.n, l))?;
    for &(item_idx, d_transf) in pls { prob.place_item(SPPlacement { item_idx, d_transf }); }
    let mut sc = DEFAULT_SPARROW_CONFIG.expl_cfg.separator_config;
    sc.sample_config.n_container_samples = 25; sc.iter_no_imprv_limit = 40; sc.strike_limit = 1;
    sc.n_workers = 1; sc.log_level = log::Level::Debug;
    let mut s = Separator::new(prob, Xoshiro256PlusPlus::seed_from_u64(rng.random()), sc);
    let k: Vec<_> = s.prob.layout().placed_items().keys().take(c.f).collect();
    s.freeze(k);
    Ok(s)
}

/// Shorten the short fabric to `goal`; the frozen period only moves as a whole
fn squeeze(inst: &Inst, start: Caps, goal: f32, seed: u64, dl: Instant, hit: &AtomicBool, log: bool) -> Result<Caps> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let (t0, term, mut lst) = (Instant::now(), Term(dl, hit), DummySolListener {});
    let stop = || hit.load(Relaxed) || Instant::now() >= dl;
    let mut best = start;
    let lp = |c: &mut Caps, tr: f64| { let (p, l) = crate::compact::shorten(inst, &c.pls, c.l, c.f, tr, &stop); c.pls = p; c.l = l; };
    let l0 = best.l;
    lp(&mut best, 8.0);
    if log { eprintln!("  {seed} cut {:.1} compacted {:.1} goal {goal:.1} f {} pieces {}", l0, best.l, best.f, best.pls.len()); }
    let mut step = 8.0f32;
    let mut lp_l = best.l; // length after the last joint compaction
    while !stop() && best.l > goal {
        let nl = (best.l - step.min((best.l - goal).max(0.5) )).max(goal);
        let d = best.l - nl;
        // take the length out at a random place of one end
        let xs = best.pls[..best.f].iter().map(|p| p.1.translation().0).fold((f32::MAX, f32::MIN), |(a, b), x| (a.min(x), b.max(x)));
        let left = rng.random_range(0.0..(xs.0 + best.l - xs.1)) < xs.0;
        let cut = if left { rng.random_range(0.0..xs.0) - 1e-2 } else { rng.random_range(xs.1..best.l) + 1e-2 };
        let mv: Vec<Pl> = best.pls.iter().map(|p| if p.1.translation().0 > cut { shift(p, -d) } else { *p }).collect();
        let fr = &mv[..best.f].to_vec();
        let mut sep = sep_for(inst, &best, nl, &mv, &mut rng)?;
        let mut pool: Vec<(SPSolution, f32)> = vec![];
        let tries = 6;
        let mut ok = false;
        for _ in 0..tries {
            let (sol, ct) = sep.separate(&term, &mut lst);
            let loss = ct.get_total_loss();
            if loss == 0.0 {
                // the frozen pieces keep their order at the front
                let all = to_pls(&sol);
                let mut rest = all; let mut n = 0;
                for q in fr { if let Some(i) = rest.iter().position(|p| p.0 == q.0 && p.1.translation() == q.1.translation() && p.1.rotation() == q.1.rotation()) { rest.swap_remove(i); n += 1; } }
                assert_eq!(n, best.f);
                best = Caps { pls: [fr.clone(), rest].concat(), f: best.f, l: nl, n: best.n };
                ok = true;
                break;
            }
            if stop() { break; }
            let at = pool.partition_point(|(_, o)| *o < loss);
            pool.insert(at, (sol, loss));
            let r: f32 = rng.random::<f32>() * rng.random::<f32>();
            let pick = pool[(r * pool.len() as f32) as usize].0.clone();
            sep.rollback(&pick, None);
            if rng.random_bool(0.5) { lns(inst, &mut sep) } else { disrupt_solution(&mut sep, &DEFAULT_SPARROW_CONFIG.expl_cfg) }
        }
        if ok {
            if best.l > goal && lp_l - best.l > 6.0 { lp(&mut best, 4.0); lp_l = best.l; }
            step = (step * 1.3).min(12.0);
            if log { eprintln!("  {seed} {:.1}s length {:.1} over {:.1}", t0.elapsed().as_secs_f32(), best.l, best.l - goal); }
        } else {
            step = (step * 0.6).max(1.0);
            if lp_l - best.l > 0.5 { lp(&mut best, 4.0); lp_l = best.l; }
        }
    }
    Ok(best)
}

/// `n` sets on the fabric: the middle repeats the best block unchanged, the search works on the two ends only (one search per thread, each from its own cut).
/// Returns the layout of the whole fabric when it fits.
pub fn caps(inst: &Inst, blocks: &[Block], n: usize, th: usize, seed: u64, dl: Instant, log: bool) -> Result<Option<(Vec<Pl>, usize)>> {
    let l = inst.inner_l();
    let cap = std::env::var("CAPW").ok().and_then(|v| v.parse().ok()).unwrap_or(1.6f32) * inst.dmax; // length of an end
    let hit = AtomicBool::new(false);
    let r: Vec<Option<(Vec<Pl>, usize)>> = crate::par(th, |i| {
        let b = &blocks[0];
        let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed * 131 + i as u64);
        let j = (((l - 2.0 * cap) / b.w - 1.0).max(0.0) as usize).min((n.max(1) - 1) / b.k);
        let goal = l - j as f32 * b.w;
        let ns = n - j * b.k;
        let c = cuts(inst, b, ns);
        let (cl, x0) = c[i % c.len()];
        if log && i == 0 { eprintln!("  k{} w {:.1} dmax {:.0} copies left out {j}, short fabric {goal:.1} with {ns} sets, crystal {:.1}, cuts {:?}", b.k, b.w, inst.dmax, ns as f32 * b.w / b.k as f32, c.iter().step_by((c.len() / 6).max(1)).map(|x| x.0 as i32).collect::<Vec<_>>()); }
        let st = cut_out(inst, b, ns, cl, x0, &mut rng);
        let r = squeeze(inst, st, goal, seed * 1000 + i as u64, dl, &hit, log).ok()?;
        if log { eprintln!("  thread {i}: ends cost {:.1} mm, allowed {:.1}", r.l - ns as f32 * b.w / b.k as f32, goal - ns as f32 * b.w / b.k as f32); }
        if r.l > goal + 1e-3 { return None; }
        let p = expand(b, &r, j);
        // normally nothing is left to separate here
        let p = attempt(inst, n, &p, &[], 1, seed, dl.max(Instant::now() + Duration::from_secs(1)), Disrupt::Lns).ok()??;
        hit.store(true, Relaxed);
        Some((p, i))
    });
    Ok(r.into_iter().flatten().next())
}
'''
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
g=open('src/global.rs',encoding='utf8').read()
g=g.replace("fn to_pls(","pub fn to_pls(")
# lns: leave frozen pieces alone
g=g.replace("    v = sep.prob.layout().placed_items().iter().map(|(k, p)| { let t = p.d_transf().translation(); ((t.0 - cx).hypot(t.1 - cy), k) }).collect();","    v = sep.prob.layout().placed_items().iter().filter(|(k, _)| !sep.frozen.contains(k)).map(|(k, p)| { let t = p.d_transf().translation(); ((t.0 - cx).hypot(t.1 - cy), k) }).collect();")
g=g.replace("    let m = ((n as f32 * sep.rng.random_range(0.04..0.15)) as usize).max(2);\n    let l = inst.inner_l();","    let m = ((n as f32 * sep.rng.random_range(0.04..0.15)) as usize).max(2);\n    let l = if sep.ct.period.is_some() { inst.inner_l() } else { sep.prob.strip_width() };")
open('src/global.rs','w',encoding='utf8',newline='\n').write(g)
