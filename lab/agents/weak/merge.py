N='work/v4/new_src/'; M='agents/weak/v4/src/'; B='agents/weak/src_w10/'
rd=lambda p: open(p,encoding='utf-8').read()
def wr(p,s): open(p,'w',encoding='utf-8',newline='\n').write(s)
def sub(s,a,b):
    assert s.count(a)==1,(s.count(a),a[:100]); return s.replace(a,b)
s=rd(N+'main.rs')
s=sub(s,"    let mut plans: (usize, Vec<ends::Plan>) = (0, vec![]);\n","""    let mut plans: (usize, Vec<ends::Plan>) = (0, vec![]);
    let mut pool = ends::Pool::default(); // ends of symmetric patterns, kept from round to round
    let mut was_far = false;
    let envf = |k: &str, d: f32| std::env::var(k).ok().and_then(|v| v.parse().ok()).unwrap_or(d);
    let tend = envf("TEND", 0.22); // share of the time kept for the last end stage
    let pooled = sym && std::env::var("OLDENDS").is_err();
    // spare fabric (%) from which the end stage starts at once / in its last turn; the whole-sheet squeeze gives about 0.25 % back
    let (sp1, sp2) = if pooled { (envf("SP1", 0.2), envf("SP2", -0.15)) } else { (0.2, 0.03) };
""")
s=sub(s,"spare > 0.2 || spare > 0.03 && left < time * 0.2 }","spare > sp1 || spare > sp2 && left < time * (tend + 0.01) }")
s=sub(s,"                let far = plans.0 == n && !plans.1.is_empty() && plans.1[0].length() - l > 40.0;\n","""                let far = if pooled { pool.sets() == n && pool.length() - l > 60.0 && !was_far } else { plans.0 == n && !plans.1.is_empty() && plans.1[0].length() - l > 40.0 };
                was_far = far;
""")
s=sub(s,"} else if spare > 0.03 {\n","} else if spare > sp2 {\n")
s=sub(s,"                    if plans.0 != n { plans = (n, vec![]); }\n","""                    if pooled && compact::is_sym(inst, &blocks[0]) { ends::caps_pool(inst, &blocks, n, th, seed * 77 + round, dl, std::env::var("CMPLOG").is_ok(), &mut pool)? } else {
                    if plans.0 != n { plans = (n, vec![]); }
""")
s=sub(s,"&mut plans.1)?.map(|x| x.0)\n","&mut plans.1)?.map(|x| x.0) }\n")
a="                if let Some(p) = r { offer(inst, &p); best = (n, p);"
s=sub(s,a,"                if pooled && pool.sets() == n { note(format!(\"{:.0} mm too long\", pool.length() - l)); }\n"+a)
s=sub(s,"let last = if best.0 < n_max && room > -0.25 && now() < time * 0.80 { time * 0.85 } else { time * 0.97 };","let keep = if room > sp2 { tend } else { 0.15 };\n        let last = if best.0 < n_max && room > sp2 - 0.3 && now() < time * (0.95 - keep) { time * (1.0 - keep) } else { time * 0.97 };")
s=sub(s,"ends::save_blocks(&f, &blocks);","ends::save_blocks(&f, &blocks); if has(\"--saveall\") { ends::save_blocks(&format!(\"{f}.{round}\"), &blocks); }")
wr(M+'main.rs',s)
s=rd(B+'ends.rs')
s=sub(s,"tested: f32 }\n\nconst FAR","tested: f32, /** whole-sheet squeeze: running, mm too long at its last start, gain expected */ sheet: (bool, f32, f32) }\n\nconst FAR")
s=sub(s,"pairs: vec![], tested: 0.0 };","pairs: vec![], ..Default::default() };")
s=sub(s,"    pool.tested = f32::MAX;","    pool.tested = f32::MAX;\n    pool.sheet = (false, f32::MAX, if pool.sheet.2 > 0.0 { pool.sheet.2 } else { env(\"SQ\", 30.0) });")
s=sub(s,"for b in blocks.iter().filter(|b| sets * b.w / (b.k as f32) < l).take(4) {","for b in blocks.iter().filter(|b| sets * b.w / (b.k as f32) < l * 1.003).take(4) {")
a="            round += 1;\n            let (x, e, kind)"
s=sub(s,a,"""            // all pieces of the shortest fabric and its wall move together, on the original outlines
            let job = { let mut g = lock.lock().unwrap(); let over = g.length() - l;
                if !g.sheet.0 && over > 0.0 && over < g.sheet.1 - 0.7 && over < g.sheet.2 + 1.0 { g.sheet.0 = true; g.sheet.1 = over; let c = g.pairs.iter().min_by(|a, b| g.len(a).total_cmp(&g.len(b))).unwrap(); Some((g.layout(inst, c), over)) } else { None } };
            if let Some((q, over)) = job {
                let t = Instant::now();
                let (p, w) = crate::compact::squeeze_sheet(inst, &q, l + over, l, 4.0, true, &|| hit.load(Relaxed) || Instant::now() >= dl);
                let done = Instant::now() < dl && !hit.load(Relaxed);
                let mut g = lock.lock().unwrap();
                g.sheet.0 = false;
                if done && w > l { g.sheet.2 = 1.15 * (l + over - w); } // not worth another try before the ends are about this close
                drop(g);
                let ok = w <= l && inst.export(&inst.shapes(&p)).0 >= n;
                if log { eprintln!("  {:.1}s SQUEEZE over {over:.1} -> {:.1} in {:.1}s {}", t0.elapsed().as_secs_f32(), w - l, t.elapsed().as_secs_f32(), if ok { "valid" } else if w <= l { "NOT VALID" } else { "" }); }
                if ok { hit.store(true, Relaxed); return Some(p); }
                continue;
            }
"""+a)
wr(M+'ends.rs',s)
g=rd(B+'global.rs'); i=g.index("/// Exchange two free pieces of different"); j=g.index("pub fn exchange_sym("); mine=g[i:j]
n=rd(N+'global.rs'); assert "exchange_free" not in n; k=n.index("pub fn exchange_sym("); p=n[:k].rstrip('\n').split('\n'); c=0
while p[-1-c].startswith('///'): c+=1
h=len('\n'.join(p[:len(p)-c]))+1
wr(M+'global.rs',n[:h]+mine+n[h:])
