exec(open('instr.py').read().split("V=")[0]); V='vendor/sparrow/src/'
f=V+'eval/fast.rs'
sub(f,[("let mut c = [0u32; 64];","let mut c = [0u32; 256];"),
("fn edges_hit(a: &Geo, d: (f32, f32), b: &Geo, r: [f32; 4]) -> bool {","fn edges_hit(a: &Geo, d: (f32, f32), b: &Geo, r: [f32; 4]) -> bool {\n    (0..a.n).step_by(256).any(|s| edges_hit_part(a, s, d, b, r))\n}\n/// Edges start..start + 256 of `a`\n#[inline(always)]\nfn edges_hit_part(a: &Geo, start: usize, d: (f32, f32), b: &Geo, r: [f32; 4]) -> bool {"),
("    for i in (0..a.n).step_by(L) {\n        let (ax, ay, bx, by) = (ld(&a.x, i) + dx","    for i in (start..a.n.min(start + 256)).step_by(L) {\n        let (ax, ay, bx, by) = (ld(&a.x, i) + dx"),
])
