s=open('src/ends.rs',encoding='utf8').read()
def r(a,b,c=1):
    global s
    assert a in s,a; s=s.replace(a,b,c)
r("struct Plan {","pub struct Plan {")
r("log: bool) -> Result<Option<(Vec<Pl>, usize)>> {\n    let l = inst.inner_l();","log: bool) -> Result<Option<(Vec<Pl>, usize)>> { caps_more(inst, blocks, n, th, seed, dl, log, &mut vec![]) }\n\n/// `keep`: plans of earlier calls for the same `n`; they compete with the plans of new blocks\npub fn caps_more(inst: &Inst, blocks: &[Block], n: usize, th: usize, seed: u64, dl: Instant, log: bool, keep: &mut Vec<Plan>) -> Result<Option<(Vec<Pl>, usize)>> {\n    let l = inst.inner_l();")
r("{ u.push(x); } }\n    let mut c = u;","{ u.push(x); } }\n    u.retain(|o| keep.iter().all(|p| (p.len - o.0).abs() > 0.5));\n    let mut c = u;")
r("    if c.is_empty() { return Ok(None); }\n","")
r("    let plans: Vec<Plan> = c.iter()","    let mut plans: Vec<Plan> = c.iter()")
r("    if plans.is_empty() { return Ok(None); }","    plans.append(keep);\n    if plans.is_empty() { return Ok(None); }\n    plans.sort_by(|a, b| a.length().total_cmp(&b.length()));\n    for p in plans.iter_mut() { p.busy = [false; 2]; p.dry = [0; 2]; }")
r("    Ok(r.into_iter().flatten().next())\n}","    *keep = plans.into_inner().unwrap();\n    keep.sort_by(|a, b| a.length().total_cmp(&b.length()));\n    keep.truncate(2 * np);\n    Ok(r.into_iter().flatten().next())\n}")
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
s=open('src/main.rs',encoding='utf8').read()
a=s.index("        if ends && best_n > 0"); b=s.index("        if tpar && best_n > 0")
s=s[:a]+s[b:]
r("    let mut round = 0u64;\n    loop {\n","""    let mut round = 0u64;
    let mut plans: (usize, Vec<ends::Plan>) = (0, vec![]);
    loop {
        if ends { // same order as below, but the N+1 search works on the two fabric ends only
            for b in blocks.iter().take(3) { let p = tile_exact(inst, b); let n = offer(inst, &p); if n > best.0 { best = (n, p); note(format!("n={n} (exact tiling)")); } }
            let mut miss = usize::MAX;
            loop { // quick wins
                let fit = (l / (blocks[0].w / blocks[0].k as f32)) as usize;
                let n = (best.0 + 1).max(fit.min(miss - 1));
                if n > fit || n >= miss || now() >= time || n * per_set > MAX_GLOBAL { break; }
                match go(&blocks, n, seed + round * 7 + n as u64, at((now() + time * 0.025).min(time)), best.0)? { Some(p) => { offer(inst, &p); best = (n, p); note(format!("n={n}")); } None => miss = n }
            }
            let left = time - now();
            if best.0 >= n_max || left < 1.0 { break; }
            let n = best.0 + 1;
            let spare = (l / (n as f32 * blocks[0].w / blocks[0].k as f32) - 1.0) * 100.0; // % of the fabric the pattern does not need for n sets
            if best.0 > 0 && n * per_set <= MAX_GLOBAL && (spare > 0.3 || left < time * 0.3) && spare > -gap_try as f32 {
                let dl = at((now() + if left < time * 0.35 { left } else { time * 0.2 }).min(time - 0.3));
                note(format!("ends n={n} spare {spare:.2}%"));
                let r = if spare > 0.1 {
                    if plans.0 != n { plans = (n, vec![]); }
                    ends::caps_more(inst, &blocks, n, th, seed * 77 + round, dl, std::env::var("CMPLOG").is_ok(), &mut plans.1)?.map(|x| x.0)
                } else { go(&blocks, n, seed * 77 + round, dl, best.0)? };
                if let Some(p) = r { offer(inst, &p); best = (n, p); note(format!("n={n} (ends)")); continue; }
                if let Some(p) = plans.1.first() { note(format!("{:.0} mm too long", p.length() - l)); }
                if time - now() < 1.0 { break; }
            }
        } else {
""")
# close the else before refining
r("        // keep improving the most promising blocks\n        round += 1;","        }\n        // keep improving the most promising blocks\n        round += 1;")
open('src/main.rs','w',encoding='utf8',newline='\n').write(s)
s=open('src/ends.rs',encoding='utf8').read()
r("    fn length(&self)","    pub fn length(&self)")
open('src/ends.rs','w',encoding='utf8',newline='\n').write(s)
