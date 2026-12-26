exec(open('instr.py').read().split("V=")[0]); V='vendor/sparrow/src/'
sub('src/inst.rs',[("        let c = DEFAULT_SPARROW_CONFIG;\n        let imp","""        let mut c = DEFAULT_SPARROW_CONFIG;
        // --poles a,b,c: at most a circles per piece in the overlap measure, b from 80 % coverage on, c from 90 %
        if let Some(p) = arg("--poles") { let p: Vec<usize> = p.split(',').map(|x| x.parse().unwrap()).collect(); c.cde_config.item_surrogate_config.n_pole_limits = [(p[0], 0.0), (p[1], 0.8), (p[2], 0.9)]; }
        if coarse { if let Some(t) = arg("--simpl") { c.poly_simpl_tolerance = Some(t.parse()?); } }
        let imp"""),
("        if let Some(r) = rots { raw.rotations = r; }","        let coarse = rots.is_some();\n        if let Some(r) = rots { raw.rotations = r; }"),
("        let dmax = items","        if std::env::var(\"SHAPES\").is_ok() { for i in &items { eprintln!(\"SHAPE vertices {} orig {} poles {} area+ {:.4}\", i.shape_cd().n_vertices(), i.shape_orig().shape.n_vertices(), i.shape_cd().surrogate().poles.len(), i.shape_cd().area / i.shape_orig().shape.area - 1.0); } }\n        let dmax = items"),
("pub const PAD","pub fn arg(k: &str) -> Option<String> { let mut a = std::env::args().skip_while(|x| x != k); a.next(); a.next() }\n\npub const PAD")])
sub('src/block.rs',[("    let mut step = if init.is_some() { 0.002f32 } else { 0.01 };","    let st: Vec<f32> = std::env::var(\"STEP\").map(|v| v.split(',').map(|x| x.parse().unwrap()).collect()).unwrap_or(vec![0.01, 0.5, 0.001]);\n    let mut step = if init.is_some() { 0.002f32 } else { st[0] };"),
("step = (step * 0.5).max(0.001);","step = (step * st[1]).max(st[2]);")])
sub(V+'sample/search.rs',[("fn prerefine_cd_config","""/// Dev: overrides of the descent steps (first init, limit, rot init, rot limit in degrees; the same for the final descent)
fn cd_params() -> &'static [f32; 8] {
    static P: std::sync::OnceLock<[f32; 8]> = std::sync::OnceLock::new();
    P.get_or_init(|| std::env::var("CDP").ok().map(|v| v.split(',').map(|x| x.parse().unwrap()).collect::<Vec<f32>>().try_into().unwrap()).unwrap_or(
        [PRE_REFINE_CD_TL_RATIOS.0, PRE_REFINE_CD_TL_RATIOS.1, PRE_REFINE_CD_R_STEPS.0.to_degrees(), PRE_REFINE_CD_R_STEPS.1.to_degrees(), SND_REFINE_CD_TL_RATIOS.0, SND_REFINE_CD_TL_RATIOS.1, SND_REFINE_CD_R_STEPS.0.to_degrees(), SND_REFINE_CD_R_STEPS.1.to_degrees()]))
}

fn prerefine_cd_config"""),
("PRE_REFINE_CD_TL_RATIOS.0,\n","cd_params()[0],\n"),("PRE_REFINE_CD_TL_RATIOS.1,\n","cd_params()[1],\n"),("PRE_REFINE_CD_R_STEPS.0,\n","cd_params()[2].to_radians(),\n"),("PRE_REFINE_CD_R_STEPS.1,\n","cd_params()[3].to_radians(),\n"),
("SND_REFINE_CD_TL_RATIOS.0,\n","cd_params()[4],\n"),("SND_REFINE_CD_TL_RATIOS.1,\n","cd_params()[5],\n"),("SND_REFINE_CD_R_STEPS.0,\n","cd_params()[6].to_radians(),\n"),("SND_REFINE_CD_R_STEPS.1,\n","cd_params()[7].to_radians(),\n")])
