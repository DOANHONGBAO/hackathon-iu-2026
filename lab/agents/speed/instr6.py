exec(open('instr.py').read().split("V=")[0]); V='vendor/sparrow/src/'
s=open(V+'optimizer/worker.rs',encoding='utf8').read()
i=s.index('                #[cfg(feature = "simd")]\n                let fast ='); j=s.index("                };\n",i)+len("                };\n")
s=s[:i]+"                let (best_sample, n_evals) = search::search_item(self.prob.layout(), item, pk, &self.ct, self.sample_config, &mut self.rng);\n"+s[j:]
open(V+'optimizer/worker.rs','w',encoding='utf8',newline='\n').write(s)
sub(V+'sample/search.rs',[("/// Algorithm 6 and Figure 7","""/// Best position for the placed item `pk`, with the evaluator that is switched on
pub fn search_item(l: &Layout, item: &Item, pk: PItemKey, ct: &crate::quantify::tracker::CollisionTracker, sc: SampleConfig, rng: &mut impl Rng) -> (Option<(DTransformation, SampleEval)>, usize) {
    #[cfg(feature = "simd")]
    if crate::eval::fast::ON.load(std::sync::atomic::Ordering::Relaxed) {
        return search_placement(l, item, Some(pk), crate::eval::fast::FastEvaluator::new(l, item, pk, ct), sc, rng);
    }
    search_placement(l, item, Some(pk), crate::eval::sep_evaluator::SeparationEvaluator::new(l, item, pk, ct), sc, rng)
}

/// Algorithm 6 and Figure 7""")])
import re
g=open('src/global.rs',encoding='utf8').read()
g,n=re.subn(r"let ev = SeparationEvaluator::new\(sep\.prob\.layout\(\), &item, (\w+), &sep\.ct\);\n",r"",g); print(n)
g,m=re.subn(r"search_placement\(sep\.prob\.layout\(\), &item, Some\((\w+)\), ev, sc, &mut (\w+)\)",r"search_item(sep.prob.layout(), &item, \1, &sep.ct, sc, &mut \2)",g); print(m)
g=g.replace("search::search_placement;","search::search_item;")
open('src/global.rs','w',encoding='utf8',newline='\n').write(g)
sub(V+'optimizer/separator.rs',[("        let t = crate::prof::now();\n        let master_sol","""        #[cfg(feature = "simd")]
        if self.workers.len() == 1 && crate::eval::fast::ON.load(std::sync::atomic::Ordering::Relaxed) { // work in place: no copies
            let w = &mut self.workers[0];
            std::mem::swap(&mut self.prob, &mut w.prob); std::mem::swap(&mut self.ct, &mut w.ct);
            let st = w.move_items();
            std::mem::swap(&mut self.prob, &mut w.prob); std::mem::swap(&mut self.ct, &mut w.ct);
            return st;
        }
        let t = crate::prof::now();
        let master_sol""")])
