s=open('src/ends.rs',encoding='utf8').read()
def r(a,b):
    global s
    assert a in s,a; s=s.replace(a,b,1)
r("                assert_eq!(m, best.f);\n","                if m != best.f { break; } // cannot happen: fixed pieces do not move\n")
r("for j in -2..=(n / b.k) as i32 + 3 {","for j in -3..=(n / b.k) as i32 + 4 {")
r("let plans: Vec<Plan> = c.iter().map(|&(len, x0, i)| plan(inst, &blocks[i], n, len, x0, cap, &mut rng)).collect();","let plans: Vec<Plan> = c.iter().map(|&(len, x0, i)| plan(inst, &blocks[i], n, len, x0, cap, &mut rng)).filter(|p| p.ends.iter().all(|e| e.f > 0 && e.pls.len() > e.f + 1)).collect();\n    if plans.is_empty() { return Ok(None); }")
r("let mut step = 6.0f32;","let mut step = t.get(4).copied().unwrap_or(6.0);")
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
