p='vendor/sparrow/src/optimizer/worker.rs'; s=open(p,encoding='utf8').read()
s=s.replace("pub struct SeparatorWorker {","/// dev statistics: moves, exact evaluations\npub static STATS: [std::sync::atomic::AtomicUsize; 4] = [const { std::sync::atomic::AtomicUsize::new(0) }; 4];\n\npub struct SeparatorWorker {",1)
s=s.replace("        SepStats { total_moves, total_evals }\n    }\n\n    pub fn move_item","        STATS[0].fetch_add(total_moves, std::sync::atomic::Ordering::Relaxed); STATS[1].fetch_add(total_evals, std::sync::atomic::Ordering::Relaxed);\n        SepStats { total_moves, total_evals }\n    }\n\n    pub fn move_item",1)
open(p,'w',encoding='utf8').write(s)
p='vendor/sparrow/src/sample/search.rs'; s=open(p,encoding='utf8').read()
s=s.replace('''        let eval = evaluator.evaluate_sample(dt, Some(best_samples.upper_bound()));
        best_samples.report(dt, eval);
        if matches''','''        let eval = evaluator.evaluate_sample(dt, Some(best_samples.upper_bound()));
        if std::env::var("FCHK").is_ok() { eprintln!("FCHK table {_v:.0} exact {:?}", evaluator.evaluate_sample(dt, None)); }
        best_samples.report(dt, eval);
        if matches''',1).replace("for (_, dt) in cand","for (_v, dt) in cand",1)
open(p,'w',encoding='utf8').write(s)
p='src/main.rs'; s=open(p,encoding='utf8').read()
s=s.replace('''            r.sort_by(f64::total_cmp);
''','''            r.sort_by(f64::total_cmp);
            { use sparrow::optimizer::worker::STATS; use std::sync::atomic::Ordering::Relaxed; let s = |i: usize| STATS[i].load(Relaxed); eprintln!("STATS moves {} evals {}", s(0), s(1)); }
''',1)
open(p,'w',encoding='utf8').write(s)
