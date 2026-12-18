//! Random-key optimisation baseline: area-sorted pieces, one of 11 placement rules per piece, BRKGA over the rule keys.
use crate::inst::{Inst, Pl};
use jagua_rs::Instant;
use jagua_rs::collision_detection::hazards::filter::NoFilter;
use jagua_rs::entities::{Item, Layout};
use jagua_rs::geometry::DTransformation;
use jagua_rs::geometry::geo_traits::TransformableFrom;
use jagua_rs::geometry::primitives::SPolygon;
use jagua_rs::probs::spp::entities::{SPPlacement, SPProblem};
use rand::rngs::Xoshiro256PlusPlus;
use rand::{RngExt, SeedableRng};
use sparrow::eval::sample_eval::{SampleEval, SampleEvaluator};
use sparrow::sample::search::{SampleConfig, search_placement};
use std::sync::Mutex;

struct RuleEval<'a> { layout: &'a Layout, item: &'a Item, buf: SPolygon, n: usize, rule: usize, l: f32, w: f32, c: (f32, f32) }
impl SampleEvaluator for RuleEval<'_> {
    fn evaluate_sample(&mut self, dt: DTransformation, _: Option<SampleEval>) -> SampleEval {
        self.n += 1;
        let t = dt.into();
        let cde = self.layout.cde();
        if cde.detect_surrogate_collision(self.item.shape_cd().surrogate(), &t, &NoFilter) { return SampleEval::Invalid; }
        self.buf.transform_from(self.item.shape_cd(), &t);
        if cde.detect_poly_collision(&self.buf, &NoFilter) { return SampleEval::Invalid; }
        let b = self.buf.bbox();
        let (l, r, d, u) = (b.x_min, self.l - b.x_max, b.y_min, self.w - b.y_max);
        let (x, y) = dt.translation();
        let loss = match self.rule {
            0 => 10.0 * l + d, 1 => 10.0 * l + u, 2 => 10.0 * r + d, 3 => 10.0 * r + u, // left/right first
            4 => 10.0 * d + l, 5 => 10.0 * u + l, 6 => 10.0 * d + r, 7 => 10.0 * u + r, // bottom/top first
            8 => (x - self.l / 2.0).hypot(y - self.w / 2.0),
            9 => (x - self.c.0).hypot(y - self.c.1), // centroid of the current layout
            _ => l.min(r) + d.min(u),                 // nearest corner
        };
        SampleEval::Clear { loss }
    }
    fn n_evals(&self) -> usize { self.n }
}

fn decode(inst: &Inst, n: usize, order: &[usize], keys: &[f32], rng: &mut Xoshiro256PlusPlus) -> (f32, Vec<Pl>) {
    let mut prob = SPProblem::new(inst.sp(n, inst.inner_l())).unwrap();
    let (mut sx, mut sy, mut sa) = (0.0, 0.0, 1e-9);
    let mut total = 0.0;
    let sc = SampleConfig { n_container_samples: 250, n_focussed_samples: 0, n_coord_descents: 2 };
    for (j, &i) in order.iter().enumerate() {
        let item = &inst.items[i];
        total += item.area();
        let ev = RuleEval { layout: prob.layout(), item, buf: item.shape_cd().as_ref().clone(), n: 0, rule: ((keys[j] * 11.0) as usize).min(10),
            l: inst.inner_l(), w: inst.w as f32, c: (sx / sa, sy / sa) };
        if let (Some((dt, SampleEval::Clear { .. })), _) = search_placement(prob.layout(), item, None, ev, sc, rng) {
            let (x, y) = dt.translation();
            sx += x * item.area(); sy += y * item.area(); sa += item.area();
            prob.place_item(SPPlacement { item_idx: i, d_transf: dt });
        }
    }
    (sa / total, prob.layout().placed_items().values().map(|p| (p.item().idx(), p.d_transf())).collect())
}

/// Returns the best complete (n, layout) found
pub fn run(inst: &Inst, start: (usize, Vec<Pl>), threads: usize, seed: u64, deadline: Instant) -> (usize, Vec<Pl>) {
    let mut best = start;
    let mut gen_seed = seed;
    'n: loop {
        let n = best.0 + 1;
        let mut order: Vec<usize> = inst.pieces.iter().enumerate().flat_map(|(i, p)| std::iter::repeat_n(i, p.qty * n)).collect();
        order.sort_by(|a, b| inst.items[*b].area().total_cmp(&inst.items[*a].area()));
        let mut pop: Vec<(f32, Vec<f32>)> = vec![];
        while Instant::now() < deadline {
            gen_seed += 1;
            let done = Mutex::new(None);
            let new = Mutex::new(vec![]);
            let next = std::sync::atomic::AtomicUsize::new(0);
            let want = if pop.is_empty() { 32 } else { 24 };
            std::thread::scope(|s| for _ in 0..threads { s.spawn(|| loop {
                let t = next.fetch_add(1, std::sync::atomic::Ordering::Relaxed);
                if t >= want || Instant::now() > deadline || done.lock().unwrap().is_some() { return; }
                let mut rng = Xoshiro256PlusPlus::seed_from_u64(gen_seed * 1000 + t as u64);
                let keys: Vec<f32> = if pop.is_empty() {
                    // warm population: t = 0..8 pure rules, the rest random mixtures
                    (0..order.len()).map(|_| if t < 9 { (t as f32 + 0.5) / 11.0 } else { rng.random() }).collect()
                } else if t < 4 { (0..order.len()).map(|_| rng.random()).collect() } else {
                    let (e, o) = (rng.random_range(0..8usize), rng.random_range(0..pop.len()));
                    (0..order.len()).map(|j| if rng.random_bool(0.7) { pop[e].1[j] } else { pop[o].1[j] }).collect()
                };
                let (f, pls) = decode(inst, n, &order, &keys, &mut rng);
                if pls.len() == order.len() { *done.lock().unwrap() = Some(pls); return; }
                new.lock().unwrap().push((f, keys));
            }); });
            if let Some(p) = done.into_inner().unwrap() { best = (n, p); continue 'n; }
            pop.extend(new.into_inner().unwrap());
            pop.sort_by(|a, b| b.0.total_cmp(&a.0));
            pop.truncate(32);
        }
        return best;
    }
}
