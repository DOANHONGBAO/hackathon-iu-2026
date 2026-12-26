s=open('src/ends.rs',encoding='utf8').read()
def r(a,b):
    global s
    assert a in s,a; s=s.replace(a,b,1)
r("/// The same end after a half turn","""/// Basin hopping for one end: widen it a little, re-place a cluster or swap two pieces, separate, compact all its pieces together
fn hop(inst: &Inst, n: usize, start: End, seed: u64, dl: Instant, hit: &AtomicBool) -> Result<End> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let term = Term(dl, hit);
    let stop = || hit.load(Relaxed) || Instant::now() >= dl;
    let t: Vec<f32> = std::env::var("TUNEH").unwrap_or("10,1,1,30".into()).split(',').map(|x| x.parse().unwrap()).collect(); // widest, tries, temperature mm, patience
    let mut best = start.clone();
    let mut cur = start;
    let (mut nh, mut ok, mut up, t0) = (0, 0, 0, Instant::now());
    while !stop() {
        nh += 1;
        let d = rng.random_range(0.0..t[0]);
        let p = stretch(&cur, d, &mut rng);
        let kick = if rng.random_bool(0.6) { Kick::Cluster } else { Kick::Swap };
        let Some(mut e) = untangle(inst, n, &cur, cur.l + d, &p, kick, t[1] as usize, t[3] as usize, &mut rng, &term)? else { continue };
        ok += 1;
        compact_end(inst, &mut e, 3.0, &stop);
        if e.l < best.l - 0.01 { up += 1; best = e.clone(); }
        if e.l < cur.l - t[2] * rng.random::<f32>().ln() { cur = e; }
        if cur.l > best.l + 4.0 * t[2] { cur = best.clone(); }
    }
    if std::env::var("CMPLOG").is_ok() { eprintln!("HOPS {nh} separated {ok} better {up} in {:.1}s", t0.elapsed().as_secs_f32()); }
    Ok(best)
}

#[derive(Clone, Copy, PartialEq)]
enum Kick { None, Cluster, Swap }

/// All pieces of the end and its wall move together
fn compact_end(inst: &Inst, c: &mut End, tr: f64, stop: &dyn Fn() -> bool) {
    let (p, d) = crate::compact::shorten(inst, &c.pls, c.l, c.f, c.left, tr, 14, stop);
    if d > 0.0 { c.pls = if c.left { p.iter().map(|p| shift(p, -d)).collect() } else { p }; c.l -= d; }
}

/// The same end after a half turn""")
a=s.index("    let lp = |c: &mut End| {"); b=s.index("    let t: Vec<f32> = std::env::var(\"TUNEE\")")
s=s[:a]+"    let lp = |c: &mut End| compact_end(inst, c, 3.0, &stop);\n"+s[b:]
a=s.index("    let goal = best.l;\n    if loose"); b=s.index("    while !stop() && bad < fails {")
s=s[:a]+s[b:]
r("            if loose > 0.0 && bad > 1 && best.l > goal + 1.0 { break; } // this attempt will not pay off\n","")
r("start: End, loose: f32, seed","start: End, seed")
r(". `loose` > 0: first widen the end by that much and re-place a cluster of pieces","")
r("first: bool, tries: usize, rng","first: Kick, tries: usize, patience: usize, rng")
r("    if first { lns(inst, &mut sep); }","    sep.config.iter_no_imprv_limit = patience;\n    match first { Kick::None => {} Kick::Cluster => lns(inst, &mut sep), Kick::Swap => disrupt_solution(&mut sep, &DEFAULT_SPARROW_CONFIG.expl_cfg) }")
r("&mv, false, tries, &mut rng","&mv, Kick::None, tries, t[3] as usize, &mut rng")
r("&q, false, 2, &mut rng","&q, Kick::None, 2, 40, &mut rng")
r("sc.iter_no_imprv_limit = std::env::var(\"TUNEE\").ok().and_then(|v| v.split(',').nth(3).and_then(|x| x.parse().ok())).unwrap_or(40);","sc.iter_no_imprv_limit = 40;")
r("match g[x].dry[s] % 3 { 1 => (g[x].ends[s].clone(), 1), 2 => (g[x].orig[s].clone(), 2), _ => (g[x].ends[s].clone(), 0) }","(g[x].ends[s].clone(), if g[x].runs[s] <= 1 || g[x].dry[s] % 4 == 3 { 0 } else { 1 })")
r("squeeze(inst, n, e, if kind == 1 { 6.0 } else { 0.0 }, sd, 99, end, &hit).ok()?","if kind == 1 { hop(inst, n, e, sd, end, &hit).ok()? } else { squeeze(inst, n, e, sd, 99, end, &hit).ok()? }")
r("                // an end that is stuck is searched again from the beginning every other time\n","                // first squeeze step by step, then hop from one local optimum to the next\n")
r("/** the ends before any search */ orig: [End; 2], ","")
r("orig: ends.clone(), ","")
r("if l1 - p.ends[s].l > 1.0","if l1 - p.ends[s].l > 1.0") if False else None
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
