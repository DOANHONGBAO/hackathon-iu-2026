s=open('src/main.rs',encoding='utf8').read()
def r(a,b):
    global s
    assert a in s,a; s=s.replace(a,b,1)
r("        let base = start(blocks, n);\n        let fresh: Vec<Pl> = (base.len() / per_set..n).flat_map(|j| extra_set(inst, sd + j as u64)).collect();\n        if tpar",
"""        let base = start(blocks, n);
        let fresh: Vec<Pl> = (base.len() / per_set..n).flat_map(|j| extra_set(inst, sd + j as u64)).collect();
        if ends && best_n > 0 && blocks[0].density(inst) > n as f64 * inst.set_area / (inst.l * inst.w) * 100.0 { // a short joint search, then the two ends on their own
            let t = Instant::now();
            if let Some(p) = attempt(inst, n, &base, &fresh, th, sd, t + (dl - t).mul_f32(0.12), Disrupt::Swap)? { return Ok(Some(p)); }
            return Ok(ends::caps(inst, blocks, n, th, sd, dl, std::env::var("CMPLOG").is_ok())?.map(|x| x.0));
        }
        if tpar""")
r("    let cmp = hop ||","    let ends = has(\"--ends\");\n    let cmp = hop ||")
open('src/main.rs','w',encoding='utf8',newline='\n').write(s)
s=open('src/ends.rs',encoding='utf8').read()
r("    let plans = std::sync::Mutex::new(plans);","    for p in plans.iter().filter(|p| p.len <= l) { if let Some(p) = attempt(inst, n, &p.layout(), &[], 1, seed, Instant::now() + Duration::from_secs(1), Disrupt::Lns)? { return Ok(Some((p, 0))); } }\n    let plans = std::sync::Mutex::new(plans);")
r('            "caps" =>','            "both" => { // as in `periodic --ends`\n                let base = start_old(&inst, &blocks, n);\n                let fresh: Vec<Pl> = (base.len() / per_set..n).flat_map(|j| extra_set(&inst, sd + j as u64)).collect();\n                match attempt(&inst, n, &base, &fresh, th, sd, t + (dl - t).mul_f32(0.12), Disrupt::Swap)? { Some(p) => Some(p), None => caps(&inst, &blocks, n, th, sd, dl, true)?.map(|(p, _)| p) }\n            }\n            "caps" =>')
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
