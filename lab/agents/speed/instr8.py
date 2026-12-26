exec(open('instr.py').read().split("V=")[0]); V='vendor/sparrow/src/'
f='src/block.rs'
sub(f,[
("thread_local! { pub static CK","thread_local! { static CKB: std::cell::RefCell<(Option<Instant>, Option<Block>)> = const { std::cell::RefCell::new((None, None)) }; }\nthread_local! { pub static CK"),
("pub fn solve_block_sym(inst: &Inst, k: usize, seed: u64, deadline: Instant, target_w: f32, init: Option<&Block>, expl: f32, sym: bool) -> Result<Block> {",
"""pub fn solve_block_sym(inst: &Inst, k: usize, seed: u64, deadline: Instant, target_w: f32, init: Option<&Block>, expl: f32, sym: bool) -> Result<Block> {
    solve_block_pat(inst, k, seed, deadline, target_w, init, expl, sym, None)
}

/// Fresh starts one after the other, each until it stagnates; the best one gets the final compression.
/// `pat`: (shortest time without improvement in seconds, the same as a share of the time the start needed for its best block)
pub fn solve_restart(inst: &Inst, k: usize, seed: u64, deadline: Instant, expl: f32, sym: bool, pat: (f32, f32)) -> Result<Block> {
    let t0 = Instant::now();
    let total = (deadline - t0).as_secs_f32();
    let end = t0 + std::time::Duration::from_secs_f32(total * expl);
    CKB.set((Some(t0), None));
    let mut best: Option<Block> = None;
    let mut n = 0;
    while Instant::now() < end {
        let b = solve_block_pat(inst, k, seed.wrapping_mul(7919).wrapping_add(n), end, 0.0, None, 1.0, sym, Some(pat))?;
        n += 1;
        if b.feasible && best.as_ref().is_none_or(|o| b.w < o.w) { CKB.with_borrow_mut(|c| c.1 = Some(b.clone())); best = Some(b); }
    }
    if std::env::var("CMPLOG").is_ok() { eprintln!("RESTART k{k} {n} starts"); }
    match best { Some(b) => solve_block_pat(inst, k, seed + 5, deadline, 0.0, Some(&b), 0.0, false, None), None => solve_block_pat(inst, k, seed, deadline, 0.0, None, expl, sym, None) }
}

#[allow(clippy::too_many_arguments)]
fn solve_block_pat(inst: &Inst, k: usize, seed: u64, deadline: Instant, target_w: f32, init: Option<&Block>, expl: f32, sym: bool, pat: Option<(f32, f32)>) -> Result<Block> {"""),
("pub pls: Vec<Pl> }\n","pub pls: Vec<Pl>, /** false: may still contain overlaps */ pub feasible: bool }\n"),
("    let mut feas = false; // the","    let (mut feas, mut last) = (init.is_some_and(|b| b.feasible), 0.0f32); // the"),
("start.elapsed().as_secs_f32() >= ck[c.len()] { let mut b = snap(&best); if !feas { b.w *= 2.0; } c.push(b); });",
 "CKB.with_borrow(|b| b.0.unwrap_or(start)).elapsed().as_secs_f32() >= ck[c.len()] { let mut b = snap(&best); if !feas { b.w *= 2.0; } if let Some(o) = CKB.with_borrow(|b| b.1.clone()) { if o.w < b.w { b = o; } } c.push(b); });\n        if let Some(p) = pat { let t = start.elapsed().as_secs_f32(); if feas && t - last > p.0.max(p.1 * last) { break; } }"),
("best = (sol, p); feas = true;","best = (sol, p); feas = true; last = start.elapsed().as_secs_f32();"),
])
s=open(f,encoding='utf8').read()
import re
s=s.replace("(x - b.1.m, y))) }).collect() };","(x - b.1.m, y))) }).collect(), feasible: true };")
s=s.replace("    Ok(Block { k, w: p.w, pls })","    Ok(Block { k, w: p.w, pls, feasible: feas })").replace("if ct.get_total_loss() == 0.0 { best = (sol, sep.ct.period.unwrap()); }","if ct.get_total_loss() == 0.0 { best = (sol, sep.ct.period.unwrap()); feas = true; }")
s=s.replace("Ok(Block { k: init.k, w: p.w, pls })","Ok(Block { k: init.k, w: p.w, pls, feasible: init.feasible })").replace("&Block { k: cur.k, w: p.w, pls }","&Block { k: cur.k, w: p.w, pls, feasible: true }")
open(f,'w',encoding='utf8',newline='\n').write(s)
sub('src/compact.rs',[("    Block { k: b.k, w, pls:","    Block { k: b.k, w, feasible: true, pls:")])
sub('src/main.rs',[("                let b = solve_block_sym(coarse.as_ref().unwrap_or(&inst), k, seed * 100 + i as u64, end, 0.0, None, 0.8, std::env::args().any(|a| a == \"--sym\")).unwrap();",
"""                let (ci, sy, sd) = (coarse.as_ref().unwrap_or(&inst), std::env::args().any(|a| a == "--sym"), seed * 100 + i as u64);
                let b = match restart() { Some(p) => block::solve_restart(ci, k, sd, end, 0.8, sy, p), None => solve_block_sym(ci, k, sd, end, 0.0, None, 0.8, sy) }.unwrap();"""),
("/// Best verified layout so far","/// --restart a,b: give up a start after max(a s, b x its time) without improvement and begin another\nfn restart() -> Option<(f32, f32)> { arg(\"--restart\").map(|v| { let v: Vec<f32> = v.split(',').map(|x| x.parse().unwrap()).collect(); (v[0], v[1]) }) }\n\n/// Best verified layout so far"),
("&|dl| solve_block_sym(coarse.unwrap_or(inst), k, seed * 1000 + i as u64 * 10 + r, dl, 0.0, None, 0.85, sym)","&|dl| match restart() { Some(p) => block::solve_restart(coarse.unwrap_or(inst), k, seed * 1000 + i as u64 * 10 + r, dl, 0.85, sym, p), None => solve_block_sym(coarse.unwrap_or(inst), k, seed * 1000 + i as u64 * 10 + r, dl, 0.0, None, 0.85, sym) }"),
])
