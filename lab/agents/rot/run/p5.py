p='vendor/sparrow/src/sample/field.rs'; s=open(p,encoding='utf8').read()
s=s.replace("get_or_init(|| { let t0 = jagua_rs::Instant::now(); let t = self.build(a, b); STATS","get_or_init(|| { let t0 = jagua_rs::Instant::now(); let t = self.derive(a, b); STATS")
s=s.replace('''    /// Loss of item a (moving) against item b (at the origin)
''','''    /// Quarter turns of both items and exchanging them map tables onto each other: only one of up to 8 variants is computed
    fn derive(&self, a: (usize, usize), b: (usize, usize)) -> Table {
        let turn = |x: (usize, usize), q: i32| {
            let p = &self.types[x.0].poses; let r = p[x.1].rot - q as f32 * std::f32::consts::FRAC_PI_2;
            (0..p.len()).find(|&i| normalize_rotation(p[i].rot - r).abs() < 1e-4).map(|i| (x.0, i))
        };
        let (u, v, q, sw) = (0..4).filter_map(|q| Some((turn(a, q)?, turn(b, q)?, q))).flat_map(|(u, v, q)| [(u, v, q, false), (v, u, q, true)]).min().unwrap();
        if (u, v) == (a, b) { return self.build(a, b); }
        let t = self.table(u, v);
        // T_ab(d) = T_uv(R^-q d), and with exchanged roles T_uv(-R^-q d)
        let q = if sw { q + 2 } else { q } % 4;
        let fwd = |x: i32, y: i32| match q { 0 => (x, y), 1 => (-y, x), 2 => (-x, -y), _ => (y, -x) };
        let (c, d) = (fwd(t.x0, t.y0), fwd(t.x0 + t.nx - 1, t.y0 + t.ny - 1));
        let (x0, y0) = (c.0.min(d.0), c.1.min(d.1));
        let (nx, ny) = ((c.0 - d.0).abs() + 1, (c.1 - d.1).abs() + 1);
        let mut w = vec![0.0; (nx * ny) as usize];
        for i in 0..t.nx { for j in 0..t.ny { let e = fwd(t.x0 + i, t.y0 + j); w[((e.0 - x0) * ny + e.1 - y0) as usize] = t.v[(i * t.ny + j) as usize]; } }
        Table { x0, y0, nx, ny, v: w }
    }

    /// Loss of item a (moving) against item b (at the origin)
''')
s=s.replace('''            let mut o = 0.0f32;
            for p in &pa.poles { for q in &pb.poles {
                let pd = p[2] + q[2] - ((p[0] + dx - q[0]).powi(2) + (p[1] + dy - q[1]).powi(2)).sqrt();
                let e = if pd >= eps { pd } else { eps * eps / (2.0 * eps - pd) };
                o += e * p[2].min(q[2]);
            } }
''','''            let mut o = f32x8::splat(0.0);
            for p in &pa.poles { for q in &soa {
                let (ex, ey, r) = (f32x8::splat(p[0] + dx) - q[0], f32x8::splat(p[1] + dy) - q[1], f32x8::splat(p[2]));
                let pd = r + q[2] - (ex * ex + ey * ey).sqrt();
                let e = pd.simd_ge(f32x8::splat(eps)).select(pd, f32x8::splat(eps * eps) / (f32x8::splat(2.0 * eps) - pd).simd_max(f32x8::splat(eps)));
                o += e * r.simd_min(q[2]);
            } }
            let o = o.reduce_sum();
''')
s=s.replace('''        let v = inside.iter()''','''        // radius 0 pads the last group: contributes nothing
        let soa: Vec<[f32x8; 3]> = pb.poles.chunks(8).map(|c| [0, 1, 2].map(|k| f32x8::from_array(std::array::from_fn(|i| c.get(i).map_or(0.0, |p| p[k]))))).collect();
        let v = inside.iter()''')
s=s.replace("type P2 =","use std::simd::prelude::*;\nuse std::simd::StdFloat;\n\ntype P2 =",1)
open(p,'w',encoding='utf8').write(s)
