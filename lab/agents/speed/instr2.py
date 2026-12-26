exec(open('instr.py').read().split("V=")[0]); V='vendor/sparrow/src/'
sub(V+'optimizer/separator.rs',[("        let secs = start.elapsed().as_secs_f32();\n        self.total_evals","        crate::prof::add(0, t_tot);\n        let secs = start.elapsed().as_secs_f32();\n        self.total_evals"),
("        let mut min_loss_sol = (self.prob.save(), self.ct.save());","        let t_tot = crate::prof::now();\n        let mut min_loss_sol = (self.prob.save(), self.ct.save());")])
sub('Cargo.toml',[('simd = ["sparrow/simd"]','simd = ["sparrow/simd"]\nprof = ["sparrow/prof"]')])
sub('src/main.rs',[('            r.sort_by(f64::total_cmp);\n            println!("k={k}','            sparrow::prof::show();\n            r.sort_by(f64::total_cmp);\n            println!("k={k}')])
