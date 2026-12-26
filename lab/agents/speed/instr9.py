exec(open('instr.py').read().split("V=")[0]); V='vendor/sparrow/src/'
f=V+'eval/fast.rs'
sub(f,[
("impl Geo {\n","""/// Square root and reciprocal from the hardware estimates with one Newton step (relative error about 1e-6)
#[cfg(all(target_arch = "x86_64", target_feature = "avx"))]
#[inline(always)]
fn fsqrt(x: F) -> F {
    let x = x.simd_max(F::splat(1e-6));
    let y: F = unsafe { std::arch::x86_64::_mm256_rsqrt_ps(x.into()).into() };
    x * y * (F::splat(1.5) - F::splat(0.5) * x * y * y)
}
#[cfg(all(target_arch = "x86_64", target_feature = "avx"))]
#[inline(always)]
fn frcp(x: F) -> F {
    let y: F = unsafe { std::arch::x86_64::_mm256_rcp_ps(x.into()).into() };
    y * (F::splat(2.0) - x * y)
}
#[cfg(not(all(target_arch = "x86_64", target_feature = "avx")))]
fn fsqrt(x: F) -> F { x.sqrt() }
#[cfg(not(all(target_arch = "x86_64", target_feature = "avx")))]
fn frcp(x: F) -> F { F::splat(1.0) / x }

impl Geo {
"""),
("ex.mul_add(ex, ey * ey).sqrt();","fsqrt(ex.mul_add(ex, ey * ey));"),
("e2 / (te - pd)","e2 * frcp(te - pd)"),
("ent: Vec<(u32, f32, f32)> }","ent: Vec<(u32, f32, f32)>, /** last weighted loss of each entry */ hot: Vec<f32> }"),
("        let len = self.ent.len().next_multiple_of(L);\n        for (v, x) in self.bx","        self.hot.clear(); self.hot.resize(self.ent.len(), 0.0);\n        let len = self.ent.len().next_multiple_of(L);\n        for (v, x) in self.bx"),
("        // deep overlaps first: they exceed the bound soonest\n","""        // the neighbour with the largest loss last time first, then the other deep overlaps: they exceed the bound soonest
        if let Some(j) = (0..n).max_by(|&a, &b| s.hot[c[a] as usize].total_cmp(&s.hot[c[b] as usize])) { c.swap(0, j); }
"""),
("match quantify(g, dd, b, (bound - loss) / w) { Some(q) => loss += q * w, None => return SampleEval::Invalid }\n            } else {","match quantify(g, dd, b, (bound - loss) / w) { Some(q) => { loss += q * w; s.hot[c[i] as usize] = q * w; } None => { s.hot[c[i] as usize] = f32::max(s.hot[c[i] as usize], bound - loss); return SampleEval::Invalid; } }\n            } else {"),
])
sub(V+'sample/coord_descent.rs',[("        let c_eval = c.map(|c| evaluator.evaluate_sample(c, Some(cd.eval)));\n","""        // The second candidate only matters if it beats the first
        let e0 = evaluator.evaluate_sample(c[0], Some(cd.eval));
        let e1 = evaluator.evaluate_sample(c[1], Some(e0.min(cd.eval)));
        let c_eval = [e0, e1];
""")])
