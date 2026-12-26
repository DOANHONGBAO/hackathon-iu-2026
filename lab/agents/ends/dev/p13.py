s=open('src/ends.rs',encoding='utf8').read()
def r(a,b):
    global s
    assert a in s,a; s=s.replace(a,b,1)
r("patience: usize, rng: &mut Xoshiro256PlusPlus, term: &Term) -> Result<Option<End>> {","patience: usize, rough: bool, rng: &mut Xoshiro256PlusPlus, term: &Term) -> Result<Option<End>> {")
r("inside length `l`; up to `tries` disruptions","inside length `l`; up to `tries` disruptions.\n/// `rough`: return the least overlapping layout when they all fail")
r("        if loss == 0.0 {","        let last = rough && tries == pool.len() + 1;\n        if loss == 0.0 || last {\n            let sol = if last && loss > 0.0 && pool.first().is_some_and(|p| p.1 < loss) { &pool[0].0 } else { &sol };")
r("let mut rest = to_pls(&sol);","let mut rest = to_pls(sol);")
r("tries, t[3] as usize, &mut rng, &term)? { best = e;","tries, t[3] as usize, false, &mut rng, &term)? { best = e;")
r("Kick::None, 2, 40, &mut rng","Kick::None, 2, 40, false, &mut rng")
r("t[1] as usize, t[3] as usize, &mut rng, &term)? else { continue };\n        ok += 1;\n        compact_end(inst, &mut e, 3.0, &stop);",
"""t[1] as usize, t[3] as usize, true, &mut rng, &term)? else { continue };
        if stop() { break; }
        // small overlaps that are left disappear when all pieces and the wall move together
        let Some((p, g)) = crate::compact::repair(inst, &e.pls, e.l, e.f, e.left, 8.0, t[4] as usize, cur.l + t[5], &stop) else { continue };
        e.pls = if e.left { p.iter().map(|p| shift(p, g)).collect() } else { p }; e.l += g;
        ok += 1;
        compact_end(inst, &mut e, 3.0, &stop);""")
r('"10,1,1,30"','"10,1,1,15,10,25"')
r("// widest, tries, temperature mm, patience","// widest, tries, temperature mm, patience, repair steps, longest layout worth repairing")
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
s=open('src/compact.rs',encoding='utf8').read()
r("/// Never returns a longer block than `b`","""/// Removes overlaps of one end by moving all its pieces and its wall together (the end may get longer). Returns the layout and how much longer
/// the end got; None when overlaps stay or the end would become longer than `max_l`.
pub fn repair(inst: &Inst, pls: &[crate::inst::Pl], l: f32, froz: usize, left: bool, tr0: f64, max_it: usize, max_l: f32, stop: &dyn Fn() -> bool) -> Option<(Vec<crate::inst::Pl>, f32)> {
    let h = SEP as f64 / 2.0 + 0.01;
    let (mut ctx, mut s) = ctx(inst, pls, 1e7, Some((h, l as f64 - h)));
    ctx.walls = (left, !left); ctx.froz = froz;
    let len = |s: &State| s.x.1 - s.x.0;
    let (l0, mut v, mut tr, mut it) = (len(&s), ctx.viol(&s), tr0, 0);
    let v0 = v;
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

/// Never returns a longer block than `b`""")
# walls may grow in repair
r("add(&[(vw, 1.0)], if shrink || fixed { 0.0 } else { 4.0 * tr }, false);","add(&[(vw, 1.0)], if shrink || fixed { 0.0 } else { 4.0 * tr }, false);")
open('src/compact.rs','w',encoding='utf8',newline='\n').write(s)
