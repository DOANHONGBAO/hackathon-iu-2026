exec(open('instr.py').read().split("V=")[0]); V='vendor/sparrow/src/'
f=V+'eval/fast.rs'
sub(f,[
("/// Square root and reciprocal from the hardware estimates with one Newton step (relative error about 1e-6)","/// Square root and reciprocal from the hardware estimates (relative error below 4e-4: hundredths of a millimetre here)"),
("""    let y: F = unsafe { std::arch::x86_64::_mm256_rsqrt_ps(x.into()).into() };
    x * y * (F::splat(1.5) - F::splat(0.5) * x * y * y)""","""    let y: F = unsafe { std::arch::x86_64::_mm256_rsqrt_ps(x.into()).into() };
    x * y"""),
("""    let y: F = unsafe { std::arch::x86_64::_mm256_rcp_ps(x.into()).into() };
    y * (F::splat(2.0) - x * y)""","""    unsafe { std::arch::x86_64::_mm256_rcp_ps(x.into()).into() }"""),
("    let mut tot = 0.0;\n    for i in 0..a.np {","    let mut s = F::splat(0.0);\n    for i in 0..a.np {"),
("        let mut s = F::splat(0.0);\n        for j in (0..b.px.len())","        for j in (0..b.px.len())"),
("            s += v * r.simd_min(r2);\n        }\n        tot += s.reduce_sum();\n        if tot > mu { return None; }\n    }\n","            s = v.mul_add(r.simd_min(r2), s);\n        }\n        if i % 4 == 3 && s.reduce_sum() > mu { return None; }\n    }\n    let tot = s.reduce_sum();\n    if tot > mu { return None; }\n"),
("""        // the neighbour with the largest loss last time first, then the other deep overlaps: they exceed the bound soonest
        if let Some(j) = (0..n).max_by(|&a, &b| s.hot[c[a] as usize].total_cmp(&s.hot[c[b] as usize])) { c.swap(0, j); }
""","        // deep overlaps first: they exceed the bound soonest\n"),
(", /** last weighted loss of each entry */ hot: Vec<f32> }"," }"),
("        self.hot.clear(); self.hot.resize(self.ent.len(), 0.0);\n",""),
("{ Some(q) => { loss += q * w; s.hot[c[i] as usize] = q * w; } None => { s.hot[c[i] as usize] = f32::max(s.hot[c[i] as usize], bound - loss); return SampleEval::Invalid; } }","{ Some(q) => loss += q * w, None => return SampleEval::Invalid }"),
])
