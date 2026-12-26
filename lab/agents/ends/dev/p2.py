import re
def sub(p,L):
    s=open(p,encoding='utf8').read()
    for a,b,c in L:
        assert s.count(a)>=1,(p,a); s=s.replace(a,b) if c==0 else s.replace(a,b,c)
    open(p,'w',encoding='utf8',newline='\n').write(s)
V='vendor/sparrow/src/optimizer/'
sub(V+'worker.rs',[
("    pub sample_config: SampleConfig,\n}","    pub sample_config: SampleConfig,\n    /// pieces that never move\n    pub frozen: Vec<PItemKey>,\n}",1),
(".filter(|pk| self.ct.get_loss(*pk) > 0.0)",".filter(|pk| self.ct.get_loss(*pk) > 0.0 && !self.frozen.contains(pk))",1)])
sub(V+'separator.rs',[
("    pub thread_pool: Option<ThreadPool>,\n}","    pub thread_pool: Option<ThreadPool>,\n    /// pieces that never move; the keys stay valid as long as the strip width is not changed\n    pub frozen: Vec<PItemKey>,\n}",1),
("                sample_config: config.sample_config,\n","                sample_config: config.sample_config,\n                frozen: vec![],\n",1),
("                sample_config: self.config.sample_config,\n","                sample_config: self.config.sample_config,\n                frozen: vec![],\n",0),
("            thread_pool: pool,\n","            thread_pool: pool,\n            frozen: vec![],\n",1),
("    /// Algorithm 9 from","    pub fn freeze(&mut self, keys: Vec<PItemKey>) {\n        for w in self.workers.iter_mut() { w.frozen = keys.clone(); }\n        self.frozen = keys;\n    }\n\n    /// Algorithm 9 from",1)])
sub('src/compact.rs',[
("struct State { c: Vec<P2>, th: Vec<f64>, w: f64 }","struct State { c: Vec<P2>, th: Vec<f64>, w: f64, /** walls of the finite fabric */ x: (f64, f64) }",1),
("hi: f64, len: Option<(f64, f64)> }","hi: f64, /** finite fabric */ len: bool, /** walls may move towards each other */ walls: bool, /** the first `froz` pieces stay where they are */ froz: usize }",1),
("if self.len.is_some() { if i == j { continue }","if self.len { if i == j || j < self.froz { continue }",1),
(".max(self.len.map_or(f64::MIN, |l| (l.0 - b[0]).max(b[2] - l.1)))",".max(if self.len { (s.x.0 - b[0]).max(b[2] - s.x.1) } else { f64::MIN })",1),
("let nv = 3 * n + 2 + 2 * pairs.len();","let nv = 3 * n + 2 + 2 * pairs.len() + 1;\n        let vl = nv - 1; // left wall; the right wall uses `vw`",1),
("if let Some((x0, x1)) = self.len {","if self.len {\n                    let (x0, x1) = s.x;",1),
("add(&[(3 * i, -1.0), (3 * i + 2, uy / r)], v[0] - x0, true)","add(&[(3 * i, -1.0), (3 * i + 2, uy / r), (vl, 1.0)], v[0] - x0, true)",1),
("add(&[(3 * i, 1.0), (3 * i + 2, -uy / r)], x1 - v[0], true)","add(&[(3 * i, 1.0), (3 * i + 2, -uy / r), (vw, -1.0)], x1 - v[0], true)",1),
("let t = if c == 2 && !free { 0.0 } else { tr };","let t = if (c == 2 && !free) || i < self.froz { 0.0 } else { tr };",1),
("let fixed = self.len.is_some();","let fixed = self.len && !self.walls;\n        if fixed || !self.len { add(&[(vl, 1.0)], 0.0, false); add(&[(vl, -1.0)], 0.0, false); }\n        else { add(&[(vl, 1.0)], 4.0 * tr, false); add(&[(vl, -1.0)], if shrink { 0.0 } else { 4.0 * tr }, false); }",1),
("(4.0 * tr).min((s.w - self.inst.min_w as f64).max(0.0))","if self.len { 4.0 * tr } else { (4.0 * tr).min((s.w - self.inst.min_w as f64).max(0.0)) }",1),
("q[vw] = 1.0; q[sl]","q[vw] = 1.0; if self.walls { q[vl] = -1.0; } q[sl]",1),
("            w: s.w + x[vw],\n","            w: if self.len { s.w } else { s.w + x[vw] },\n            x: if self.walls { (s.x.0 + x[vl], s.x.1 + x[vw]) } else { s.x },\n",1),
("p.1.rotation() as f64).collect(), w: w as f64 };","p.1.rotation() as f64).collect(), w: w as f64, x: len.unwrap_or((0.0, 0.0)) };",1),
("hi: inst.w - 0.02 - h, len }, s)","hi: inst.w - 0.02 - h, len: len.is_some(), walls: false, froz: 0 }, s)",1),
("/// Never returns a longer block than `b`","""/// Shortens a finite layout of length `l`: the pieces and both walls move together, the first `froz` pieces are fixed. Same order of pieces.
pub fn shorten(inst: &Inst, pls: &[crate::inst::Pl], l: f32, froz: usize, tr0: f64, stop: &dyn Fn() -> bool) -> (Vec<crate::inst::Pl>, f32) {
    let h = SEP as f64 / 2.0 + 0.01;
    let (mut ctx, mut s) = ctx(inst, pls, 1e7, Some((h, l as f64 - h)));
    ctx.walls = true; ctx.froz = froz;
    let len = |s: &State| s.x.1 - s.x.0;
    let (l0, t0, mut tr, mut it) = (len(&s), Instant::now(), tr0, 0);
    while tr > 0.02 && it < 60 && !stop() {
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
    if std::env::var("CMPLOG").is_ok() { eprintln!("SHORTEN pieces {} length {:.2} -> {:.2} in {it} steps {:.2}s", pls.len(), l, l as f64 + len(&s) - l0, t0.elapsed().as_secs_f32()); }
    if len(&s) >= l0 - 1e-3 { return (pls.to_vec(), l); }
    let d = s.x.0 - h;
    (ctx.id.iter().enumerate().map(|(x, i)| (*i, DTransformation::new(s.th[x] as f32, ((s.c[x][0] - d) as f32, s.c[x][1] as f32)))).collect(), (len(&s) + 2.0 * h) as f32)
}

/// Never returns a longer block than `b`""",1)])
s=open(V+'explore.rs',encoding='utf8').read()
s=s.replace(".filter(|(_, pi)| pi.shape().surrogate().convex_hull_area >= ch_area_cutoff);",".filter(|(k, pi)| pi.shape().surrogate().convex_hull_area >= ch_area_cutoff && !frozen.contains(k));")
s=s.replace("    let large_items = sep","    let frozen = sep.frozen.clone();\n    let large_items = sep",1)
s=s.replace(".filter(|(pk, _)| *pk != pk1) //",".filter(|(pk, _)| *pk != pk1 && !frozen.contains(pk)) //")
s=s.replace("into_iter().filter(|c1_pk| *c1_pk != pk2)","into_iter().filter(|c1_pk| *c1_pk != pk2 && !frozen.contains(c1_pk))")
s=s.replace("into_iter().filter(|c2_pk| *c2_pk != pk1)","into_iter().filter(|c2_pk| *c2_pk != pk1 && !frozen.contains(c2_pk))")
open(V+'explore.rs','w',encoding='utf8',newline='\n').write(s)
