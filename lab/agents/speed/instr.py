import re
def sub(f, pairs):
    s=open(f,encoding='utf8').read()
    for a,b in pairs:
        assert s.count(a)>=1,(f,a); s=s.replace(a,b,1)
    open(f,'w',encoding='utf8',newline='\n').write(s)
V='vendor/sparrow/src/'
sub(V+'eval/sep_evaluator.rs',[
("        self.n_evals += 1;\n        let cde = self.layout.cde();\n        let loss_bound","        let _t = crate::prof::now();\n        let r = self.evaluate_periodic_(p, dt, upper_bound);\n        crate::prof::add(1, _t);\n        r\n    }\n    #[inline(always)]\n    fn evaluate_periodic_(&mut self, p: crate::quantify::tracker::Period, dt: DTransformation, upper_bound: Option<SampleEval>) -> SampleEval {\n        self.n_evals += 1;\n        let cde = self.layout.cde();\n        let loss_bound"),
("            let shape = self.shape_buff.transform_from(self.item.shape_cd().as_ref(), &img.compose());\n","            let t = crate::prof::now();\n            let shape = self.shape_buff.transform_from(self.item.shape_cd().as_ref(), &img.compose());\n            crate::prof::add(2, t);\n"),
("""            if cde.collect_surrogate_collisions_until(shape, &NoFilter, &mut self.collector, &mut should_stop)
                || cde.collect_poly_collisions_until(shape, &NoFilter, &mut self.collector, &mut should_stop) {
                return SampleEval::Invalid;
            }
""","""            let t = crate::prof::now();
            let stop = cde.collect_surrogate_collisions_until(shape, &NoFilter, &mut self.collector, &mut should_stop);
            crate::prof::add(3, t);
            if stop { return SampleEval::Invalid; }
            let t = crate::prof::now();
            let stop = cde.collect_poly_collisions_until(shape, &NoFilter, &mut self.collector, &mut should_stop);
            crate::prof::add(4, t);
            if stop { return SampleEval::Invalid; }
"""),
])
sub(V+'eval/collision_loss.rs',[
("        let Some(extra_loss) = self.calc_weighted_loss_bounded(hazard, shape, remaining) else {","        let t = crate::prof::now();\n        let q = self.calc_weighted_loss_bounded(hazard, shape, remaining);\n        crate::prof::add(5, t);\n        let Some(extra_loss) = q else {"),
])
sub(V+'optimizer/worker.rs',[
("                let q = partner(","                let t = crate::prof::now();\n                let q = partner("),
("                let new_pk = self.move_item(pk, new_dt);","                crate::prof::add(10, t);\n                let t = crate::prof::now();\n                let new_pk = self.move_item(pk, new_dt);"),
("self.move_item(q, im); }\n","self.move_item(q, im); }\n                crate::prof::add(6, t);\n"),
])
sub(V+'optimizer/separator.rs',[
("""            let w = &mut self.workers[0];
            w.load(&master_sol, &self.ct);
            let st = w.move_items();
            self.prob.restore(&w.prob.save());
            self.ct = w.ct.clone();
            return st;""","""            let w = &mut self.workers[0];
            w.load(&master_sol, &self.ct);
            crate::prof::add(7, t);
            let st = w.move_items();
            let t = crate::prof::now();
            self.prob.restore(&w.prob.save());
            self.ct = w.ct.clone();
            crate::prof::add(7, t);
            return st;"""),
("        let master_sol = self.prob.save();\n","        let t = crate::prof::now();\n        let master_sol = self.prob.save();\n"),
("                self.ct.update_weights();","                let t = crate::prof::now();\n                self.ct.update_weights();\n                crate::prof::add(9, t);"),
("        let old = self.ct.period.expect(\"not periodic\");","        let t = crate::prof::now();\n        let old = self.ct.period.expect(\"not periodic\");"),
("        self.reset(Some(new));\n        Ok(())","        self.reset(Some(new));\n        crate::prof::add(8, t);\n        Ok(())"),
])
