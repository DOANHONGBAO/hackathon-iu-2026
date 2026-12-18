//! Periodic block: pack `k` sets on a cylinder (pattern repeats every `w` mm along the fabric length).
use crate::inst::{Inst, Pl};
use anyhow::Result;
use jagua_rs::Instant;
use jagua_rs::geometry::DTransformation;
use jagua_rs::probs::spp::entities::{SPPlacement, SPProblem, SPSolution};
use rand::rngs::Xoshiro256PlusPlus;
use rand::{RngExt, SeedableRng};
use sparrow::config::DEFAULT_SPARROW_CONFIG;
use sparrow::consts::LBF_SAMPLE_CONFIG;
use sparrow::optimizer::explore::disrupt_solution;
use sparrow::optimizer::lbf::LBFBuilder;
use sparrow::optimizer::separator::Separator;
use sparrow::quantify::tracker::Period;
use sparrow::util::listener::DummySolListener;
use sparrow::util::terminator::BasicTerminator;

#[derive(Clone, Debug)]
pub struct Block { pub k: usize, pub w: f32, /** x in [0,w) */ pub pls: Vec<Pl> }

impl Block { pub fn density(&self, i: &Inst) -> f64 { self.k as f64 * i.set_area / (self.w as f64 * i.w) } }

pub fn until(t: Instant) -> BasicTerminator { BasicTerminator { timeout: Some(t) } }

pub fn solve_block(inst: &Inst, k: usize, seed: u64, deadline: Instant, target_w: f32, init: Option<&Block>, expl: f32) -> Result<Block> {
    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let cfg = DEFAULT_SPARROW_CONFIG;
    let d = inst.dmax + 2.0;
    let min_w = inst.min_w;
    let start = Instant::now();
    let (w0, pls) = match init {
        Some(b) => (b.w, b.pls.clone()),
        None => {
            let lbf = LBFBuilder::new(inst.sp(k, (inst.set_area * k as f64 / inst.w) as f32), Xoshiro256PlusPlus::seed_from_u64(rng.random()), LBF_SAMPLE_CONFIG)?.construct()?.prob;
            (lbf.strip_width().max(min_w), lbf.layout().placed_items().values().map(|pi| (pi.item().idx(), pi.d_transf())).collect())
        }
    };
    let per = Period::new(w0, d);
    let mut prob = SPProblem::new(inst.sp(k, per.container_width()))?;
    for (item_idx, dt) in pls {
        let (x, y) = dt.translation();
        prob.place_item(SPPlacement { item_idx, d_transf: per.wrap(DTransformation::new(dt.rotation(), (x + per.m, y))) });
    }
    let mut sc = cfg.expl_cfg.separator_config;
    // tuned on six development files: far less patience than Sparrow's default (200 iterations, 3 strikes)
    sc.sample_config.n_container_samples = 25; sc.iter_no_imprv_limit = 40; sc.strike_limit = 1;
    if let Ok(v) = std::env::var("TUNE") { // dev only: container,focussed,descents,no_improve,strikes
        let v: Vec<usize> = v.split(',').map(|x| x.parse().unwrap()).collect();
        sc.sample_config.n_container_samples = v[0]; sc.sample_config.n_focussed_samples = v[1]; sc.sample_config.n_coord_descents = v[2]; sc.iter_no_imprv_limit = v[3]; sc.strike_limit = v[4];
    }
    sc.n_workers = 1; sc.log_level = log::Level::Debug;
    let mut sep = Separator::new_periodic(prob, Xoshiro256PlusPlus::seed_from_u64(rng.random()), sc, Some(per));
    let total = (deadline - start).as_secs_f32();
    let expl_end = start + std::time::Duration::from_secs_f32(total * expl);
    let term = until(expl_end);
    let mut lst = DummySolListener {};
    let mut best: (SPSolution, Period) = (sep.prob.save(), per);
    let mut pool: Vec<(SPSolution, f32)> = vec![];
    let lns_p: f64 = std::env::var("LNSP").ok().and_then(|v| v.parse().ok()).unwrap_or(0.5);
    let mut step = if init.is_some() { 0.002f32 } else { 0.01 };
    // exploration
    while Instant::now() < expl_end {
        let (sol, ct) = sep.separate(&term, &mut lst);
        let loss = ct.get_total_loss();
        if loss == 0.0 {
            let p = sep.ct.period.unwrap();
            best = (sol, p);
            if p.w <= target_w { break; }
            if !pool.is_empty() { step = (step * 0.5).max(0.001); }
            pool.clear();
            let nw = (p.w * (1.0 - step)).max(min_w);
            if nw >= p.w { break; }
            let split = rng.random_range(0.0..p.w);
            sep.change_period(nw, split)?;
        } else {
            let at = pool.partition_point(|(_, o)| *o < loss);
            pool.insert(at, (sol, loss));
            let r: f32 = rng.random::<f32>() * rng.random::<f32>();
            let pick = pool[(r * pool.len() as f32) as usize].0.clone();
            sep.rollback(&pick, None);
            if lns_p > 0.0 && rng.random_bool(lns_p) { crate::global::lns(inst, &mut sep) } else { disrupt_solution(&mut sep, &cfg.expl_cfg) }
        }
    }
    // compression
    let term = until(deadline);
    while Instant::now() < deadline && best.1.w > target_w {
        let f = (start.elapsed().as_secs_f32() / total - expl).max(0.0) / (1.0 - expl);
        let st = 0.001 + f * (0.00005 - 0.001);
        sep.prob.restore(&best.0); sep.reset(Some(best.1));
        let nw = (best.1.w * (1.0 - st)).max(min_w);
        if nw >= best.1.w { break; }
        let split = rng.random_range(0.0..best.1.w);
        sep.change_period(nw, split)?;
        let (sol, ct) = sep.separate(&term, &mut lst);
        if ct.get_total_loss() == 0.0 { best = (sol, sep.ct.period.unwrap()); }
    }
    let p = best.1;
    let pls = best.0.layout_snapshot().placed_items().values().map(|pi| {
        let (x, y) = pi.d_transf().translation();
        (pi.item().idx(), DTransformation::new(pi.d_transf().rotation(), (x - p.m, y)))
    }).collect();
    Ok(Block { k, w: p.w, pls })
}
