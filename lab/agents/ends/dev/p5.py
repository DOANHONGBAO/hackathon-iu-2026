def sub(p,L):
    s=open(p,encoding='utf8').read()
    for a,b in L:
        assert a in s,(p,a); s=s.replace(a,b,1)
    open(p,'w',encoding='utf8',newline='\n').write(s)
sub('vendor/sparrow/src/quantify/tracker.rs',[
("    pub period: Option<Period>,\n}","    pub period: Option<Period>,\n    /// pieces that may stick out of the container (fixed pieces at an open side)\n    pub exempt: Vec<PItemKey>,\n}"),
("            period,\n        };","            period,\n            exempt: vec![],\n        };"),
("                BasicHazardEntity::Exterior => {","                BasicHazardEntity::Exterior if self.exempt.contains(&pk) => {}\n                BasicHazardEntity::Exterior => {")])
sub('vendor/sparrow/src/optimizer/separator.rs',[
("                self.ct = CollisionTracker::new_periodic(self.prob.layout(), self.ct.period);\n            }\n","                self.ct = CollisionTracker::new_periodic(self.prob.layout(), self.ct.period);\n                let f = self.frozen.clone(); self.exempt(&f);\n            }\n"),
("        self.frozen = keys;\n    }","        self.exempt(&keys);\n        self.frozen = keys;\n    }\n\n    fn exempt(&mut self, keys: &[PItemKey]) {\n        for k in keys { let i = self.ct.pk_idx_map[*k]; self.ct.container_collisions[i].loss = 0.0; }\n        self.ct.exempt = keys.to_vec();\n    }")])
sub('src/compact.rs',[
("(0..self.id.len()).map(|i| { let b = bbox(","(self.froz..self.id.len()).map(|i| { let b = bbox("),
("            for v in pose(&self.sh[self.id[i]].hull, s.c[i], s.th[i]) {","            if i >= self.froz { for v in pose(&self.sh[self.id[i]].hull, s.c[i], s.th[i]) {"),
("(3 * i + 2, ux / r)], self.hi - v[1], true); }\n            }","(3 * i + 2, ux / r)], self.hi - v[1], true); }\n            } }")])
s=open('src/ends.rs',encoding='utf8').read()
i=s.index("/// Two fabric ends joined by"); s=s[:i]+'''/// One end of the fabric: the first `f` pieces are fixed (the periodic pattern begins there), the others may move.
/// The wall is at x = 0 (`left`) or at x = `l`; the other side is open.
#[derive(Clone)]
struct End { pls: Vec<Pl>, f: usize, l: f32, left: bool }

/// A periodic layout cut along the piece outlines, `len` long, with its two ends taken out
struct Plan { mid: Vec<Pl>, ends: [End; 2], l0: [f32; 2], /** shift of the right end */ rx: f32, len: f32, busy: [bool; 2], runs: [usize; 2], tag: String }
impl Plan {
    fn length(&self) -> f32 { self.len - (self.l0[0] - self.ends[0].l) - (self.l0[1] - self.ends[1].l) }
    fn layout(&self) -> Vec<Pl> {
        let g = self.l0[0] - self.ends[0].l;
        let e = &self.ends;
        e[0].pls[e[0].f..].iter().copied().chain(self.mid.iter().map(|p| shift(p, -g))).chain(e[1].pls[e[1].f..].iter().map(|p| shift(p, self.rx - g))).collect()
    }
}

struct Term<'a>(Instant, &'a AtomicBool);
impl sparrow::util::terminator::Terminator for Term<'_> {
    fn kill(&self) -> bool { Instant::now() > self.0 || self.1.load(Relaxed) }
    fn new_timeout(&mut self, _: Duration) {}
    fn timeout_at(&self) -> Option<Instant> { Some(self.0) }
}

fn shift(p: &Pl, dx: f32) -> Pl { let (x, y) = p.1.translation(); (p.0, DTransformation::new(p.1.rotation(), (x + dx, y))) }

/// x-extent of a piece
fn ext(inst: &Inst, p: &Pl) -> (f32, f32) {
    let (s, c) = p.1.rotation().sin_cos(); let x = p.1.translation().0;
    inst.items[p.0].shape_cd().vertices().iter().map(|v| v.0 * c - v.1 * s + x).fold((f32::MAX, f32::MIN), |(a, b), x| (a.min(x), b.max(x)))
}

/// Cut the endless pattern along the piece outlines: for every cut position the shortest fabric that holds `n` complete sets.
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

/// `n` sets of the pattern behind the cut `x0`; surplus pieces are taken from the ends. `cap`: depth of an end that will be searched
fn plan(inst: &Inst, b: &Block, n: usize, l: f32, x0: f32, cap: f32, rng: &mut Xoshiro256PlusPlus) -> Plan {
    let h = crate::inst::SEP / 2.0 + 0.01;
    let mut v: Vec<Pl> = vec![];
    for p in &b.pls { for j in -2..=(n / b.k) as i32 + 3 {
        let q = shift(p, j as f32 * b.w - x0 + h);
        let e = ext(inst, &q);
        if e.0 >= h - 2e-3 && e.1 <= l - h + 2e-3 { v.push(q); }
    } }
    let bias = rng.random_range(-0.3..0.3) * b.w;
    for t in 0..inst.pieces.len() {
        let have = v.iter().filter(|p| p.0 == t).count();
        for _ in inst.pieces[t].qty * n..have { // the copy closest to an end leaves
            let i = (0..v.len()).filter(|i| v[*i].0 == t).min_by(|i, j| { let f = |i: usize| { let e = ext(inst, &v[i]); (e.0 + bias).min(l - e.1) }; f(*i).total_cmp(&f(*j)) }).unwrap();
            v.swap_remove(i);
        }
    }
    let cap = cap.min(l * 0.4);
    let (le, z): (Vec<Pl>, Vec<Pl>) = v.into_iter().partition(|p| p.1.translation().0 < cap);
    let (ri, mid): (Vec<Pl>, Vec<Pl>) = z.into_iter().partition(|p| p.1.translation().0 > l - cap);
    let lw = le.iter().map(|p| ext(inst, p).1).fold(0.0, f32::max) + 5.0;
    let rx = ri.iter().map(|p| ext(inst, p).0).fold(l, f32::min) - 5.0;
    let fl: Vec<Pl> = mid.iter().filter(|p| ext(inst, p).0 < lw).copied().collect();
    let fr: Vec<Pl> = mid.iter().filter(|p| ext(inst, p).1 > rx).map(|p| shift(p, -rx)).collect();
    let (nl, nr) = (fl.len(), fr.len());
    let ends = [End { pls: [fl, le].concat(), f: nl, l: lw, left: true }, End { pls: [fr, ri.iter().map(|p| shift(p, -rx)).collect()].concat(), f: nr, l: l - rx, left: false }];
    Plan { mid, ends, l0: [lw, l - rx], rx, len: l, busy: [false; 2], runs: [0; 2], tag: format!("k{} {:.1} cut {l:.1}", b.k, b.w) }
}

fn sep_for(inst: &Inst, n: usize, f: usize, l: f32, pls: &[Pl], rng: &mut Xoshiro256PlusPlus) -> Result<Separator> {
    let mut prob = SPProblem::new(inst.sp(n, l))?;
    for &(item_idx, d_transf) in pls { prob.place_item(SPPlacement { item_idx, d_transf }); }
    let mut sc = DEFAULT_SPARROW_CONFIG.expl_cfg.separator_config;
    sc.sample_config.n_container_samples = 25; sc.iter_no_imprv_limit = 40; sc.strike_limit = 1;
    sc.n_workers = 1; sc.log_level = log::Level::Debug;
    let mut s = Separator::new(prob, Xoshiro256PlusPlus::seed_from_u64(rng.random()), sc);
    let k: Vec<_> = s.prob.layout().placed_items().keys().take(f).collect();
    s.freeze(k);
    Ok(s)
}

/// Move the wall of one end inwards until `fails` steps in a row fail or `dl`
fn squeeze(inst: &Inst, n: usize, start: End, seed: u64, fails: usize, dl: Instant, hit: &AtomicBool) -> Result<End> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let (term, mut lst) = (Term(dl, hit), DummySolListener {});
    let stop = || hit.load(Relaxed) || Instant::now() >= dl;
    let mut best = start;
    let lp = |c: &mut End| {
        let (p, d) = crate::compact::shorten(inst, &c.pls, c.l, c.f, c.left, 8.0, 10, &stop);
        if d > 0.0 { c.pls = if c.left { p.iter().map(|p| shift(p, -d)).collect() } else { p }; c.l -= d; }
    };
    let mut step = 6.0f32;
    let mut bad = 0;
    let mut lp_l = f32::MAX; // length after the last joint compaction
    while !stop() && bad < fails {
        let d = step;
        // take the length out at a random place of this end
        let fx = best.pls[..best.f].iter().map(|p| p.1.translation().0).fold((f32::MAX, f32::MIN), |(a, b), x| (a.min(x), b.max(x)));
        let cut = if best.left { rng.random_range(-1.0..fx.0.max(1.0)) - 1e-2 } else { rng.random_range(fx.1.min(best.l - 1.0)..best.l) + 1e-2 };
        let mv: Vec<Pl> = best.pls.iter().enumerate().map(|(i, p)| if if i < best.f { best.left } else { p.1.translation().0 > cut } { shift(p, -d) } else { *p }).collect();
        let fr = mv[..best.f].to_vec();
        let mut sep = sep_for(inst, n, best.f, best.l - d, &mv, &mut rng)?;
        let mut pool: Vec<(SPSolution, f32)> = vec![];
        let mut ok = false;
        for _ in 0..4 {
            let (sol, ct) = sep.separate(&term, &mut lst);
            let loss = ct.get_total_loss();
            if loss == 0.0 {
                let mut rest = to_pls(&sol); let mut m = 0;
                for q in &fr { if let Some(i) = rest.iter().position(|p| p.0 == q.0 && p.1.translation() == q.1.translation() && p.1.rotation() == q.1.rotation()) { rest.swap_remove(i); m += 1; } }
                assert_eq!(m, best.f);
                best = End { pls: [fr.clone(), rest].concat(), l: best.l - d, ..best };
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
        if ok { step = (step * 1.3).min(12.0); bad = 0; } else {
            step = (step * 0.5).max(0.7); bad += 1;
            if lp_l - best.l > 0.5 { let l = best.l; lp(&mut best); lp_l = best.l; if l - best.l > 0.5 { bad = 0; } }
        }
    }
    Ok(best)
}

/// `n` sets on the fabric: the middle repeats a block unchanged, the search works on the two ends only, one after the other and independently.
/// Several blocks and cuts compete; the plan closest to the fabric length gets the time.
pub fn caps(inst: &Inst, blocks: &[Block], n: usize, th: usize, seed: u64, dl: Instant, log: bool) -> Result<Option<(Vec<Pl>, usize)>> {
    let l = inst.inner_l();
    let env = |k: &str, d: f32| std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d);
    let (cap, np) = (env("CAPW", 1.2) * inst.dmax, env("NPLAN", 6.0) as usize);
    let t0 = Instant::now();
    let slice = (dl - t0).mul_f32(0.12);
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    // candidates: the shortest cuts of every block that is dense enough, two different cuts at least 5 mm apart
    let mut c: Vec<(f32, f32, usize)> = vec![];
    for (i, b) in blocks.iter().enumerate().filter(|(_, b)| n as f32 * b.w / (b.k as f32) < l) {
        let mut own: Vec<(f32, f32, usize)> = vec![];
        for (len, x0) in cuts(inst, b, n) { if own.iter().all(|o| (o.1 - x0).abs() > 5.0) { own.push((len, x0, i)); } if own.len() >= np { break; } }
        c.extend(own);
    }
    c.sort_by(|a, b| a.0.total_cmp(&b.0));
    c.truncate(np);
    if c.is_empty() { return Ok(None); }
    let plans: Vec<Plan> = c.iter().map(|&(len, x0, i)| plan(inst, &blocks[i], n, len, x0, cap, &mut rng)).collect();
    if log { for p in &plans { eprintln!("  {} over {:.1}; pieces fixed+free {}+{} {}+{}", p.tag, p.len - l, p.ends[0].f, p.ends[0].pls.len() - p.ends[0].f, p.ends[1].f, p.ends[1].pls.len() - p.ends[1].f); } }
    let plans = std::sync::Mutex::new(plans);
    let hit = AtomicBool::new(false);
    let r: Vec<Option<(Vec<Pl>, usize)>> = crate::par(th, |i| {
        let mut round = 0u64;
        while Instant::now() < dl && !hit.load(Relaxed) {
            round += 1;
            let (x, s, e) = {
                let mut g = plans.lock().unwrap();
                // least remaining length first, with a handicap for every earlier run
                let Some((x, s)) = (0..g.len()).flat_map(|x| [(x, 0), (x, 1)]).filter(|(x, s)| !g[*x].busy[*s])
                    .min_by(|a, b| { let f = |(x, s): (usize, usize)| g[x].length() + 5.0 * g[x].runs[s] as f32 + 0.1 * g[x].runs[1 - s] as f32; f(*a).total_cmp(&f(*b)) }) else { std::thread::sleep(Duration::from_millis(5)); continue };
                g[x].busy[s] = true; g[x].runs[s] += 1;
                (x, s, g[x].ends[s].clone())
            };
            let l1 = e.l;
            let e = squeeze(inst, n, e, seed * 1000 + 100 * i as u64 + round, 4, (Instant::now() + slice).min(dl), &hit).ok()?;
            let mut g = plans.lock().unwrap();
            let p = &mut g[x];
            p.busy[s] = false;
            if e.l < l1 { p.ends[s] = e; }
            if log { eprintln!("  {:.1}s {} side {s} run {}: -{:.1} -> over {:.1}", t0.elapsed().as_secs_f32(), p.tag, p.runs[s], l1 - p.ends[s].l, p.length() - l); }
            if p.length() <= l {
                let q = p.layout();
                drop(g);
                // normally nothing is left to separate here
                if let Some(p) = attempt(inst, n, &q, &[], 1, seed, dl.max(Instant::now() + Duration::from_secs(1)), Disrupt::Lns).ok()? { hit.store(true, Relaxed); return Some((p, i)); }
            }
        }
        None
    });
    Ok(r.into_iter().flatten().next())
}
'''
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
