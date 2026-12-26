exec(open('instr.py').read().split("V=")[0]); V='vendor/sparrow/src/'
sub(V+'eval/mod.rs',[("mod collision_loss;","mod collision_loss;\n#[cfg(feature = \"simd\")]\npub mod fast;")])
sub(V+'optimizer/worker.rs',[("""                // Create an 'evaluator'""","""                #[cfg(feature = "simd")]
                if crate::eval::fast::CHECK.load(std::sync::atomic::Ordering::Relaxed) { crate::eval::fast::check(self.prob.layout(), item, pk, &self.ct, &mut self.rng); }
                // Create an 'evaluator'"""),
("""                let evaluator = SeparationEvaluator::new(self.prob.layout(), item, pk, &self.ct);
""",""),
("""                let (best_sample, n_evals) =
                    search::search_placement(self.prob.layout(), item, Some(pk), evaluator, self.sample_config, &mut self.rng);
""","""                #[cfg(feature = "simd")]
                let fast = crate::eval::fast::ON.load(std::sync::atomic::Ordering::Relaxed);
                #[cfg(not(feature = "simd"))]
                let fast = false;
                let (best_sample, n_evals) = if fast {
                    #[cfg(feature = "simd")]
                    { search::search_placement(self.prob.layout(), item, Some(pk), crate::eval::fast::FastEvaluator::new(self.prob.layout(), item, pk, &self.ct), self.sample_config, &mut self.rng) }
                    #[cfg(not(feature = "simd"))]
                    unreachable!()
                } else {
                    search::search_placement(self.prob.layout(), item, Some(pk), SeparationEvaluator::new(self.prob.layout(), item, pk, &self.ct), self.sample_config, &mut self.rng)
                };
"""),
])
sub(V+'quantify/tracker.rs',[("        // Compute which hazards are currently colliding with the item\n","""        #[cfg(feature = "simd")]
        if crate::eval::fast::ON.load(std::sync::atomic::Ordering::Relaxed) {
            let c = crate::eval::fast::losses(l, pk, self.period, |q, loss| { let j = self.pk_idx_map[q]; self.pair_collisions[(idx, j)].loss = loss; });
            self.container_collisions[idx].loss = c;
            return;
        }

        // Compute which hazards are currently colliding with the item
""")])
sub('src/main.rs',[("    let time: f32 = get(\"--time\"","    if a.iter().any(|x| x == \"--fast\") { sparrow::eval::fast::ON.store(true, std::sync::atomic::Ordering::Relaxed); }\n    if std::env::var(\"FASTCHK\").is_ok() { sparrow::eval::fast::CHECK.store(true, std::sync::atomic::Ordering::Relaxed); }\n    let time: f32 = get(\"--time\"")])
