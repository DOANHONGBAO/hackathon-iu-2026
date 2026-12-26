import re
p='src/main.rs'; s=open(p,encoding='utf8').read()
s=s.replace('''    if best.0 == 0 { best = lbf_max(inst, seed)?; note("fallback".into()); }
    Ok(best)
}''','''    if let Ok(f) = std::env::var("SAVEB") { ends::save_blocks(&f, &blocks[..blocks.len().min(6)]); }
    if best.0 == 0 { best = lbf_max(inst, seed)?; note("fallback".into()); }
    Ok(best)
}''')
s=s.replace("mod compact;\n","mod compact;\nmod ends;\n")
s=s.replace('''        "block" => {''','''        "ends" => return ends::dev(&a[1], &get("--blocks", ""), th, seed, time, &get("--method", "old"), &get("--margins", "0.5"), get("--b", "0").parse()?, &out),
        "block" => {''',1)
open(p,'w',encoding='utf8').write(s)
