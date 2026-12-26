s=open('src/ends.rs',encoding='utf8').read()
def r(a,b):
    global s
    assert a in s,a; s=s.replace(a,b,1)
# separate one step -> helper closure moved into a function
a=s.index("/// Move the wall of one end inwards until"); b=s.index("/// `n` sets on the fabric: the middle repeats")
s=s[:a]+'''/// Try to separate the end layout `pls` (first `f` pieces fixed) inside length `l`; up to `tries` disruptions
fn untangle(inst: &Inst, n: usize, c: &End, l: f32, pls: &[Pl], first: bool, tries: usize, rng: &mut Xoshiro256PlusPlus, term: &Term) -> Result<Option<End>> {
    use sparrow::util::terminator::Terminator;
    let fr = pls[..c.f].to_vec();
    let mut sep = sep_for(inst, n, c.f, l, pls, rng)?;
    if first { lns(inst, &mut sep); }
    let mut pool: Vec<(SPSolution, f32)> = vec![];
    for _ in 0..tries {
        let (sol, ct) = sep.separate(term, &mut DummySolListener {});
        let loss = ct.get_total_loss();
        if loss == 0.0 {
            let mut rest = to_pls(&sol); let mut m = 0;
            for q in &fr { if let Some(i) = rest.iter().position(|p| p.0 == q.0 && p.1.translation() == q.1.translation() && p.1.rotation() == q.1.rotation()) { rest.swap_remove(i); m += 1; } }
            if m != c.f { return Ok(None); } // cannot happen: fixed pieces do not move
            return Ok(Some(End { pls: [fr, rest].concat(), l, f: c.f, left: c.left }));
        }
        if term.kill() { break; }
        let at = pool.partition_point(|(_, o)| *o < loss);
        pool.insert(at, (sol, loss));
        let r: f32 = rng.random::<f32>() * rng.random::<f32>();
        let pick = pool[(r * pool.len() as f32) as usize].0.clone();
        sep.rollback(&pick, None);
        if rng.random_bool(0.5) { lns(inst, &mut sep) } else { disrupt_solution(&mut sep, &DEFAULT_SPARROW_CONFIG.expl_cfg) }
    }
    Ok(None)
}

/// Change the length of an end by `d` at a random place; the fixed pieces move as a whole
fn stretch(e: &End, d: f32, rng: &mut Xoshiro256PlusPlus) -> Vec<Pl> {
    let fx = e.pls[..e.f].iter().map(|p| p.1.translation().0).fold((f32::MAX, f32::MIN), |(a, b), x| (a.min(x), b.max(x)));
    let cut = if e.left { rng.random_range(-1.0..fx.0.max(1.0)) - 1e-2 } else { rng.random_range(fx.1.min(e.l - 1.0)..e.l) + 1e-2 };
    e.pls.iter().enumerate().map(|(i, p)| if if i < e.f { e.left } else { p.1.translation().0 > cut } { shift(p, d) } else { *p }).collect()
}

/// Move the wall of one end inwards until `dl`. `loose` > 0: first widen the end by that much and re-place a cluster of pieces
fn squeeze(inst: &Inst, n: usize, start: End, loose: f32, seed: u64, fails: usize, dl: Instant, hit: &AtomicBool) -> Result<End> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let term = Term(dl, hit);
    let stop = || hit.load(Relaxed) || Instant::now() >= dl;
    let mut best = start;
    let lp = |c: &mut End| {
        let (p, d) = crate::compact::shorten(inst, &c.pls, c.l, c.f, c.left, 8.0, 10, &stop);
        if d > 0.0 { c.pls = if c.left { p.iter().map(|p| shift(p, -d)).collect() } else { p }; c.l -= d; }
    };
    let t: Vec<f32> = std::env::var("TUNEE").unwrap_or("4,0.7,4,40".into()).split(',').map(|x| x.parse().unwrap()).collect();
    let (tries, min_step, fails) = (t[0] as usize, t[1], (t[2] as usize).min(fails));
    let mut step = t.get(4).copied().unwrap_or(6.0);
    let mut bad = 0;
    let mut lp_l = f32::MAX; // length after the last joint compaction
    let goal = best.l;
    if loose > 0.0 {
        let l = best.l + loose;
        let p = stretch(&best, loose, &mut rng);
        match untangle(inst, n, &best, l, &p, true, tries, &mut rng, &term)? { Some(e) => best = e, None => return Ok(best) }
    }
    while !stop() && bad < fails {
        let d = step;
        let mv = stretch(&best, -d, &mut rng);
        if let Some(e) = untangle(inst, n, &best, best.l - d, &mv, false, tries, &mut rng, &term)? { best = e; step = (step * 1.3).min(12.0); bad = 0; } else {
            step = (step * 0.5).max(min_step); bad += 1;
            if lp_l - best.l > 0.5 { let l = best.l; lp(&mut best); lp_l = best.l; if l - best.l > 0.5 { bad = 0; } }
            if loose > 0.0 && bad > 1 && best.l > goal + 1.0 { break; } // this attempt will not pay off
        }
    }
    Ok(best)
}

/// The same end after a half turn of the fabric, set against the fixed pieces of `to` (same pieces, other side)
fn half_turn(inst: &Inst, from: &End, to: &End, n: usize, seed: u64, dl: Instant, hit: &AtomicBool) -> Result<Option<End>> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let h = (inst.w - 2.0 * crate::inst::PAD) as f32;
    let turn = |p: &Pl| { let (x, y) = p.1.translation(); (p.0, DTransformation::new(p.1.rotation() + std::f32::consts::PI, (from.l - x, h - y))) };
    // the fixed pieces of both sides tell how far the pattern has to move along the fabric: median over pairs of equal pieces
    let fr: Vec<Pl> = from.pls[..from.f].iter().map(turn).collect();
    let c: Vec<f32> = fr.iter().flat_map(|a| to.pls[..to.f].iter().filter(|b| b.0 == a.0 && (b.1.translation().1 - a.1.translation().1).abs() < 25.0 && (b.1.rotation() - a.1.rotation()).cos() > 0.985).map(|b| b.1.translation().0 - a.1.translation().0)).collect();
    let Some((m, dx)) = c.iter().map(|d| (c.iter().filter(|e| (**e - d).abs() < 12.0).count(), *d)).max_by_key(|x| x.0) else { return Ok(None) };
    if m < to.f.min(from.f) / 3 { return Ok(None); }
    // new wall position in the frame of `to`; its fixed pieces stay relative to the open side
    let l = if to.left { let d = -dx; from.l.min(to.l) * 0.0 + to.l + d } else { from.l + dx };
    let sh = if to.left { -dx } else { 0.0 };
    let free: Vec<Pl> = from.pls[from.f..].iter().map(turn).map(|p| shift(&p, dx + sh)).collect();
    if l >= to.l - 0.5 { return Ok(None); }
    let p: Vec<Pl> = to.pls[..to.f].iter().map(|p| shift(p, sh)).chain(free).collect();
    for more in [0.0, 1.5, 4.0] { // a little extra length when the pattern is not exactly symmetric
        if l + more >= to.l - 0.5 { break; }
        let q = if more > 0.0 { let e = End { pls: p.clone(), f: to.f, l, left: to.left }; stretch(&e, more, &mut rng) } else { p.clone() };
        if let Some(e) = untangle(inst, n, to, l + more, &q, false, 2, &mut rng, &Term(dl, hit))? { return Ok(Some(e)); }
    }
    Ok(None)
}

'''+s[b:]
r("                let e = if g[x].dry[s] % 2 == 1 { g[x].orig[s].clone() } else { g[x].ends[s].clone() };\n                (x, s, e)\n",
"""                let (e, kind) = if g[x].turn[s] { (g[x].ends[1 - s].clone(), 3) } else { match g[x].dry[s] % 3 { 1 => (g[x].ends[s].clone(), 1), 2 => (g[x].orig[s].clone(), 2), _ => (g[x].ends[s].clone(), 0) } };
                if kind == 3 { g[x].turn[s] = false; }
                (x, s, e, kind, g[x].ends[s].clone())
""")
r("let (x, s, e) = {","let (x, s, e, kind, own) = {")
r("            let e = squeeze(inst, n, e, seed * 1000 + 100 * i as u64 + round, 99, (Instant::now() + slice).min(dl), &hit).ok()?;\n",
"""            let (sd, end) = (seed * 1000 + 100 * i as u64 + round, (Instant::now() + slice).min(dl));
            let e = if kind == 3 { half_turn(inst, &e, &own, n, sd, end, &hit).ok()?.unwrap_or(own) } else { squeeze(inst, n, e, if kind == 1 { 6.0 } else { 0.0 }, sd, 99, end, &hit).ok()? };
""")
r("            if e.l < l1 { p.ends[s] = e; }","            if e.l < l1 { p.ends[s] = e; if p.same && l1 - p.ends[s].l > 1.0 && kind != 3 { p.turn[1 - s] = true; } }")
r("side {s} run {}: -{:.1}","side {s} run {} kind {kind}: -{:.1}")
r("p.dry[s] += 1; }","p.dry[s] += (kind != 3) as usize; }")
r("dry: [usize; 2], tag","dry: [usize; 2], /** both ends hold the same pieces */ same: bool, /** the other end got better: try its half turn here */ turn: [bool; 2], tag")
r("    Plan { mid, orig","    let same = inst.half_turn() && { let f = |e: &End| { let mut v: Vec<usize> = e.pls[e.f..].iter().map(|p| p.0).collect(); v.sort(); v }; f(&ends[0]) == f(&ends[1]) };\n    Plan { mid, same, turn: [false; 2], orig")
r("- bonus *","- if g[x].turn[s] { 1e4 } else { 0.0 } - bonus *")
r('eprintln!("  {} over {:.1}; pieces fixed+free {}+{} {}+{}", p.tag,','eprintln!("  {} same {} over {:.1}; pieces fixed+free {}+{} {}+{}", p.tag, p.same,')
r("    Ok(r.into_iter().flatten().next())\n}","""    if log { let g = plans.lock().unwrap(); let p = g.iter().min_by(|a, b| a.length().total_cmp(&b.length())).unwrap(); eprintln!("  COST {:.1}", p.length() - n as f32 * p.sw); }
    Ok(r.into_iter().flatten().next())
}""")
r("struct Plan { mid","struct Plan { /** length of one set in the pattern */ sw: f32, mid")
r("Plan { mid, same","Plan { sw: b.w / b.k as f32, mid, same")
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
