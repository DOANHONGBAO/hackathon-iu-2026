exec(open('instr.py').read().split("V=")[0]); V='vendor/sparrow/src/'
f=V+'eval/fast.rs'
sub(f,[("    let mut e = [[0.0f32; 4]; 256];\n    let mut n = 0;","    let mut e = [const { std::mem::MaybeUninit::<[f32; 4]>::uninit() }; 256];\n    let mut n = 0;"),
("{ e[n] = [a.x[i + j] + d.0, a.y[i + j] + d.1, a.x[i + j + 1] + d.0, a.y[i + j + 1] + d.1]; n += 1; }","{ e[n].write([a.x[i + j] + d.0, a.y[i + j] + d.1, a.x[i + j + 1] + d.0, a.y[i + j + 1] + d.1]); n += 1; }"),
("    let z = F::splat(0.0);\n","    let e: &[[f32; 4]] = unsafe { std::slice::from_raw_parts(e.as_ptr() as *const [f32; 4], n) };\n    let z = F::splat(0.0);\n"),
("for q in &e[..n] {","for q in e {"),
("out: &mut [u32; 256]","out: &mut [u32]"),("if n < 256 { out[n]","if n < out.len() { out[n]"),
("let mut c = [0u32; 256];","let mut c = [0u32; 64];"),
("""            if poles_hit(g, dd, b, 4) {""","""            let t = crate::prof::now();
            let hit = poles_hit(g, dd, b, 4);
            crate::prof::add(3, t);
            if hit {"""),
("            if collide(g, dd, [bb[0] - o, bb[1], bb[2] - o, bb[3]], b) {","            let t = crate::prof::now();\n            let hit = collide(g, dd, [bb[0] - o, bb[1], bb[2] - o, bb[3]], b);\n            crate::prof::add(4, t);\n            if hit {"),
("        let mut s = SCR.with_borrow_mut(|v| v.pop()).unwrap_or_default();\n        s.base","        let t = crate::prof::now();\n        let mut s = SCR.with_borrow_mut(|v| v.pop()).unwrap_or_default();\n        s.base"),
("        let pen2 = s.base.pen * s.base.pen;\n","        let pen2 = s.base.pen * s.base.pen;\n        crate::prof::add(11, t);\n"),
("fn quantify(a: &Geo, d: (f32, f32), b: &Geo, max: f32) -> Option<f32> {","fn quantify(a: &Geo, d: (f32, f32), b: &Geo, max: f32) -> Option<f32> {\n    let t = crate::prof::now();\n    let r = quantify_(a, d, b, max);\n    crate::prof::add(5, t);\n    r\n}\n#[inline(always)]\nfn quantify_(a: &Geo, d: (f32, f32), b: &Geo, max: f32) -> Option<f32> {"),
])
