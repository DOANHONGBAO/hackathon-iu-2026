s=open('src/compact.rs',encoding='utf8').read()
def r(a,b,c=1):
    global s
    assert a in s,a; s=s.replace(a,b,c)
r("struct Shape { hull: Vec<P2>,","struct Shape { /** convex hull */ conv: Vec<P2>, hull: Vec<P2>,")
r("parts: convex_parts(&v), hull: v }","parts: convex_parts(&v), conv: convex_hull(&v), hull: v }")
r("/// Distance of two convex polygons","""fn convex_hull(v: &[P2]) -> Vec<P2> {
    let mut p = v.to_vec();
    p.sort_by(|a, b| a[0].total_cmp(&b[0]).then(a[1].total_cmp(&b[1])));
    let mut half = |it: &mut dyn Iterator<Item = &P2>| { let mut h: Vec<P2> = vec![]; for &q in it { while h.len() > 1 && cross(h[h.len() - 2], h[h.len() - 1], q) <= 1e-9 { h.pop(); } h.push(q); } h.pop(); h };
    let mut a = half(&mut p.iter()); a.extend(half(&mut p.iter().rev())); a
}

/// Distance of two convex polygons""")
r("/** the first `froz` pieces stay where they are */ froz: usize }","/** the first `froz` pieces stay where they are */ froz: usize, /** one line for pieces whose convex hulls are apart by more than this */ apart: f64 }")
r("froz: 0 }, s)","froz: 0, apart: f64::MAX }, s)")
r("                for (a, ba) in &q[i] {","""                if self.apart < f64::MAX {
                    let a = pose(&self.sh[self.id[i]].conv, s.c[i], s.th[i]);
                    let b = pose(&self.sh[self.id[j]].conv, [s.c[j][0] + dx, s.c[j][1]], s.th[j]);
                    let (d, nn, o) = sep(&a, &b);
                    if d > reach { continue; }
                    if d > self.apart { out.push(Pair { i, j, k: k as f64, a, b, d, n: nn, o }); continue; }
                }
                for (a, ba) in &q[i] {""")
r("ctx.walls = (left, !left); ctx.froz = froz;","ctx.walls = (left, !left); ctx.froz = froz; ctx.apart = apart();",2)
r("fn ltol()","fn apart() -> f64 { std::env::var(\"APART\").ok().and_then(|v| v.parse().ok()).unwrap_or(1.5) }\nfn ltol()")
open('src/compact.rs','w',encoding='utf8',newline='\n').write(s)
s=open('src/ends.rs',encoding='utf8').read()
r("e.left, 8.0, t[4] as usize","e.left, 4.0, t[4] as usize")
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
