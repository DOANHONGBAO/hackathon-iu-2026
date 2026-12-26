s=open('src/compact.rs',encoding='utf8').read()
def r(a,b,c=1):
    global s
    assert a in s,a; s=s.replace(a,b,c)
r("/** walls may move towards each other */ walls: bool","/** the left / right wall may move */ walls: (bool, bool)")
r("let fixed = self.len && !self.walls;\n        if fixed || !self.len {","let fixed = self.len && !self.walls.1;\n        if !self.len || !self.walls.0 {")
r("if self.walls { q[vl] = -1.0; }","if self.walls.0 { q[vl] = -1.0; }")
r("x: if self.walls { (s.x.0 + x[vl], s.x.1 + x[vw]) } else { s.x }","x: (if self.walls.0 { s.x.0 + x[vl] } else { s.x.0 }, if self.walls.1 { s.x.1 + x[vw] } else { s.x.1 })")
r("walls: false","walls: (false, false)")
r("/// Shortens a finite layout of length `l`: the pieces and both walls move together, the first `froz` pieces are fixed. Same order of pieces.","/// Shortens one end of a finite layout of length `l`: its pieces and its wall (`left` or right) move together, the first `froz` pieces are fixed.\n/// Same order of pieces; returns how far the wall moved.")
r("froz: usize, tr0: f64, stop: &dyn Fn() -> bool) -> (Vec<crate::inst::Pl>, f32)","froz: usize, left: bool, tr0: f64, max_it: usize, stop: &dyn Fn() -> bool) -> (Vec<crate::inst::Pl>, f32)")
r("ctx.walls = true;","ctx.walls = (left, !left);")
r("tr > 0.02 && it < 60 && !stop()","tr > 0.05 && it < max_it && !stop()")
r('eprintln!("SHORTEN pieces {} length {:.2} -> {:.2} in {it} steps {:.2}s", pls.len(), l, l as f64 + len(&s) - l0,','eprintln!("SHORTEN pieces {} by {:.2} in {it} steps {:.2}s", pls.len(), l0 - len(&s),')
r("return (pls.to_vec(), l); }\n    let d = s.x.0 - h;\n","return (pls.to_vec(), 0.0); }\n")
r("((s.c[x][0] - d) as f32, s.c[x][1] as f32)))).collect(), (len(&s) + 2.0 * h) as f32)","(s.c[x][0] as f32, s.c[x][1] as f32)))).collect(), (l0 - len(&s)) as f32)")
open('src/compact.rs','w',encoding='utf8',newline='\n').write(s)
s=open('src/ends.rs',encoding='utf8').read()
r('''    let lp = |c: &mut Caps, tr: f64| { let (p, l) = crate::compact::shorten(inst, &c.pls, c.l, c.f, tr, &stop); c.pls = p; c.l = l; };
''','''    // joint compaction, one end after the other
    let lp = |c: &mut Caps, tr: f64, it: usize| for left in [true, false] {
        let e: Vec<(f32, f32)> = c.pls.iter().map(|p| ext(inst, p)).collect();
        let m = mid(c);
        let own = |i: usize| i >= c.f && (c.pls[i].1.translation().0 < m) == left;
        let edge = (0..c.pls.len()).filter(|i| own(*i)).map(|i| if left { e[i].1 } else { -e[i].0 }).fold(f32::MIN, f32::max) + 40.0;
        let near: Vec<usize> = (0..c.f).filter(|i| if left { e[*i].0 < edge } else { -e[*i].1 < edge }).collect();
        let ids: Vec<usize> = near.iter().copied().chain((c.f..c.pls.len()).filter(|i| own(*i))).collect();
        if ids.len() == near.len() { continue; }
        let sub: Vec<Pl> = ids.iter().map(|i| c.pls[*i]).collect();
        let (p, d) = crate::compact::shorten(inst, &sub, c.l, near.len(), left, tr, it, &stop);
        if d <= 0.0 { continue; }
        for (i, p) in ids.iter().zip(p).skip(near.len()) { c.pls[*i] = p; }
        if left { for p in c.pls.iter_mut() { *p = shift(p, -d); } }
        c.l -= d;
    };
''')
r("    lp(&mut best, 8.0);\n    if log { eprintln!(\"  {seed} cut {:.1} compacted {:.1} goal {goal:.1} f {} pieces {}\", l0, best.l, best.f, best.pls.len()); }","    if log { eprintln!(\"  {seed} cut {:.1} goal {goal:.1} f {} pieces {}\", l0, best.f, best.pls.len()); }\n    let mut nsep = 0;")
r("            let (sol, ct) = sep.separate(","            nsep += 1;\n            let (sol, ct) = sep.separate(")
r('''            if best.l > goal && lp_l - best.l > 6.0 { lp(&mut best, 4.0); lp_l = best.l; }
''','')
r('''eprintln!("  {seed} {:.1}s length {:.1} over {:.1}", t0.elapsed().as_secs_f32(), best.l, best.l - goal);''','''eprintln!("  {seed} {:.1}s over {:.1} step {d:.1} separations {nsep}", t0.elapsed().as_secs_f32(), best.l - goal);''')
r('''            if lp_l - best.l > 0.5 { lp(&mut best, 4.0); lp_l = best.l; }
''','''            if step < 3.0 && lp_l - best.l > 0.5 { lp(&mut best, 8.0, 10); lp_l = best.l; if log { eprintln!("  {seed} {:.1}s over {:.1} compacted", t0.elapsed().as_secs_f32(), best.l - goal); } }
''')
r("let mut lp_l = best.l;","let mut lp_l = f32::MAX;")
r('''    let m = c.pls[..c.f].iter().map(|p| p.1.translation().0).fold((f32::MAX, f32::MIN), |(a, b), x| (a.min(x), b.max(x)));
    let m = (m.0 + m.1) / 2.0;
''','''    let m = mid(c);
''')
r('''/// Repeat the frozen''','''/// Middle of the frozen period: separates the two ends
fn mid(c: &Caps) -> f32 { let m = c.pls[..c.f].iter().map(|p| p.1.translation().0).fold((f32::MAX, f32::MIN), |(a, b), x| (a.min(x), b.max(x))); (m.0 + m.1) / 2.0 }

/// Repeat the frozen''')
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
