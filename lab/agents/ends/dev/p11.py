s=open('src/compact.rs',encoding='utf8').read()
def r(a,b):
    global s
    assert a in s,a; s=s.replace(a,b,1)
r("        let n = self.id.len();\n        let reach","        let t0 = Instant::now();\n        let n = self.id.len();\n        let reach")
r("        lp.solve();\n","        let t1 = t0.elapsed().as_secs_f32();\n        lp.solve();\n        if std::env::var(\"LPT\").is_ok() { eprintln!(\"LP tr {tr:.2} pieces {n} pairs {} rows {m} vars {nv} build {t1:.3}s total {:.3}s iter {} {:?}\", pairs.len(), t0.elapsed().as_secs_f32(), lp.solution.iterations, lp.solution.status); }\n")
r("max_iter: 60, tol_gap_abs: 1e-5, tol_gap_rel: 1e-5, tol_feas: 1e-7,","max_iter: 60, tol_gap_abs: ltol(), tol_gap_rel: ltol(), tol_feas: ltol() * 0.01,")
r("/// Finite","/// Finite") if "/// Finite" in s else None
s=s.replace("struct Shape {","fn ltol() -> f64 { std::env::var(\"LTOL\").ok().and_then(|v| v.parse().ok()).unwrap_or(1e-5) }\n\nstruct Shape {",1)
open('src/compact.rs','w',encoding='utf8',newline='\n').write(s)
s=open('src/ends.rs',encoding='utf8').read()
r('            "caps" =>','''            "lp" => { // dev: joint compaction of the untouched ends, alone
                let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
                let tr: f64 = std::env::var("TR").ok().and_then(|v| v.parse().ok()).unwrap_or(8.0);
                for (len, x0) in cuts(&inst, &b, n).into_iter().step_by(5).take(3) {
                    let p = plan(&inst, &b, n, len, x0, 1.2 * inst.dmax, &mut rng);
                    let t = Instant::now();
                    let d: Vec<f32> = p.ends.iter().map(|e| crate::compact::shorten(&inst, &e.pls, e.l, e.f, e.left, tr, 60, &|| false).1).collect();
                    println!("LPTEST {} cost {:.1} gain {d:.1?} -> {:.1} in {:.2}s", p.tag, len - n as f32 * p.sw, len - n as f32 * p.sw - d[0] - d[1], t.elapsed().as_secs_f32());
                }
                continue;
            }
            "caps" =>''')
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
