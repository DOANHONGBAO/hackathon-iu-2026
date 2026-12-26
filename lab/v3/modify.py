from pathlib import Path
def src(name):return Path('solver/src/'+name+'.rs').read_text()
def save(name,s):Path('v3/src/'+name+'.rs').write_text(s)
g=src('global').replace('usize)]) -> Vec<Pl> {','usize)]) -> (Vec<Pl>, f32) {').replace('best.1.into_iter().map(|p| clamp(inst, p, l)).collect()', '(best.1.into_iter().map(|p| clamp(inst, p, l)).collect(),best.0)')
g+="""
pub fn probe(inst:&Inst,n:usize,pls:&[Pl],fresh:&[Pl],th:usize,seed:u64,seconds:f32,deadline:Instant)->Result<(Vec<Pl>,f32,f32)>{
    let mut rng=Rng::seed_from_u64(seed);
    let mut sep=separator(inst,n,&[pls,fresh].concat(),th,&mut rng)?;
    if !fresh.is_empty(){
        let pks=sep.prob.layout().placed_items().keys().skip(pls.len()).collect();
        reinsert(inst,&mut sep,pks);
    }
    let before=sep.ct.get_total_loss();
    if before==0. {return Ok((to_pls(&sep.prob.save()),0.,0.))}
    let stop=deadline.min(Instant::now()+std::time::Duration::from_secs_f32(seconds));
    let (s,c)=sep.separate(&until(stop),&mut DummySolListener);
    Ok((to_pls(&s),before,c.get_total_loss()))
}
"""
save('global',g)
s='mod diverse;\n'+src('main')
s=s.replace('let rank =','let v3=std::env::args().any(|a|a=="--v3");\n    let rank =').replace('b.truncate(24);','if v3 { diverse::select(b,inst); } else { b.truncate(24); }')
s=s.replace('n: usize| -> Vec<Pl> {','n: usize| -> (Vec<Pl>,f32) {')
a=s.index('        let base = start(blocks, n);')
b=s.index('    };',a)
s=s[:a]+"""
        let t=Instant::now();
        let budget=dl.saturating_duration_since(t).as_secs_f32();
        let candidates=if v3 && budget>1.0 {blocks.len().min(4)} else {1};
        let slice=(budget*0.2/candidates as f32).min(0.4);
        let mut winner=None;
        let mut best_score=f64::INFINITY;
        for i in 0..candidates {
            if i>0 && t.elapsed().as_secs_f32()>budget*0.32 {break}
            let mut alt;
            let group=if i==0 {blocks} else {alt=blocks.to_vec();alt.swap(0,i);&alt};
            let (base,boundary)=start(group,n);
            let fresh:Vec<Pl>=(base.len()/per_set..n).flat_map(|j|extra_set(inst,sd+j as u64)).collect();
            if candidates==1 { return attempt(inst,n,&base,&fresh,th,sd,dl,Disrupt::Swap); }
            let (p,before,after)=probe(inst,n,&base,&fresh,th,sd,slice,dl)?;
            let ratio=after as f64/(before as f64+1e-12);
            let deficit=blocks[0].density(inst)-group[0].density(inst);
            let cost=(after as f64).ln_1p()+0.10*(before as f64).ln_1p()+0.4*ratio+
                     12.*deficit+0.1*(boundary as f64/10000.).ln_1p();
            eprintln!("probe n={n} i={i} density={:.6} boundary={boundary:.3} initial={before:.5} residual={after:.5} score={cost:.5}",group[0].density(inst));
            if after==0. {return Ok(Some(p))}
            if cost<best_score {best_score=cost;winner=Some((i,p));}
        }
        if let Some((i,p))=winner {
            eprintln!("choose n={n} i={i}");
            attempt(inst,n,&p,&[],th,sd,dl,Disrupt::Swap)
        } else {Ok(None)}
"""+s[b:]
save('main',s)
