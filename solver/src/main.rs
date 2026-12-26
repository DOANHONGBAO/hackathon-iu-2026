//! IT Hackathon 2026 Finals — 0°/180° Strip-Packing Marker Solver (`finals-nest`).
//!
//! Combines our vendored AVX2 SIMD Sparrow GLS separator + 2-angle lazy NFP tables
//! (`nfp45` extended to 256 types) + Fast LBF + Bottom-Up Seam-Zipping (`--stitch`) +
//! adaptive Swap/LNS exploration + exact-polygon 2-DOF banded Cholesky LP compaction (`lp2`)
//! with zero required knife gap and optional stagnation early-stop (`--stale-sec`).
mod lp2;
mod model;

use anyhow::{Context, Result};
use jagua_rs::entities::PItemKey;
use jagua_rs::geometry::DTransformation;
use jagua_rs::probs::spp::entities::{SPPlacement, SPProblem, SPSolution};
use jagua_rs::Instant;
use lp2::{max_violation, squeeze_exact, ExactPiece};
use model::{LockedInput, MarkerTask, OrientMode, RawInput, SolveTelemetry, StitchBlock, VariantPlan};
use rand::rngs::Xoshiro256PlusPlus;
use rand::{RngExt, SeedableRng};
use rand_distr::{Distribution, Normal};
use sparrow::config::DEFAULT_SPARROW_CONFIG;
use sparrow::optimizer::explore::disrupt_solution;
use sparrow::optimizer::lbf::LBFBuilder;
use sparrow::optimizer::separator::Separator;
use sparrow::sample::search::{search_item, SampleConfig};
use sparrow::sample::uniform_sampler::convert_sample_to_closest_feasible;
use sparrow::util::listener::DummySolListener;
use sparrow::util::terminator::Terminator;
use std::collections::{BTreeMap, HashMap};
use std::sync::atomic::Ordering;
use std::time::Duration;

struct DeadlineTerm {
    end: Instant,
}
impl Terminator for DeadlineTerm {
    fn kill(&self) -> bool { Instant::now() >= self.end }
    fn new_timeout(&mut self, _: Duration) {}
    fn timeout_at(&self) -> Option<Instant> { Some(self.end) }
}

/// --warm-step: how far a warm start is widened and how big its first shrink steps are (share of the width)
static WARM_STEP: std::sync::OnceLock<f32> = std::sync::OnceLock::new();
fn warm_step() -> f32 { *WARM_STEP.get().unwrap_or(&0.008) }

struct SymGuard;
impl Drop for SymGuard {
    fn drop(&mut self) {
        sparrow::optimizer::worker::FLAT_SYM.set(false);
    }
}

/// After a disruption: put the partner of every piece that moved back on its 180-degree image.
fn restore_symmetry(sep: &mut Separator, before: &[(usize, DTransformation)]) {
    use sparrow::optimizer::worker::{flat_dist, flat_image, pair_of};
    let items: Vec<(PItemKey, usize, DTransformation, bool)> = sep.prob.layout().placed_items().iter().map(|(k, p)| {
        let (i, dt) = (p.item().idx(), p.d_transf());
        (k, i, dt, !before.iter().any(|(j, d)| *j == i && flat_dist(*d, dt) < 0.01))
    }).collect();
    let mut open = vec![true; items.len()];
    for a in 0..items.len() {
        if !open[a] { continue; }
        let im = flat_image(sep.prob.layout(), items[a].2);
        if let Some(b) = (0..items.len()).find(|&b| b != a && open[b] && items[b].1 == pair_of(items[a].1) && flat_dist(im, items[b].2) < 0.5) {
            open[a] = false;
            open[b] = false;
        }
    }
    let mut rest: Vec<usize> = (0..items.len()).filter(|&i| open[i]).collect();
    // two types that are each other's image: a moved piece leads, its follower comes from the other type
    let (two, one): (Vec<usize>, Vec<usize>) = rest.iter().partition(|&&i| pair_of(items[i].1) != items[i].1);
    rest = one;
    let mut firsts: Vec<usize> = two.iter().map(|&i| items[i].1).filter(|&t| t < pair_of(t)).collect();
    firsts.sort_unstable();
    firsts.dedup();
    for t in firsts {
        let side = |ty: usize, moved_first: bool| { let mut v: Vec<usize> = two.iter().copied().filter(|&i| items[i].1 == ty).collect(); v.sort_by_key(|&i| items[i].3 != moved_first); v };
        for (a, b) in side(t, true).into_iter().zip(side(pair_of(t), false)) {
            let (lead, follow) = if items[a].3 || !items[b].3 { (a, b) } else { (b, a) };
            let im = flat_image(sep.prob.layout(), items[lead].2);
            sep.move_item(items[follow].0, im);
        }
    }
    rest.sort_by_key(|&i| (items[i].1, !items[i].3));
    let mut i = 0;
    while i + 1 < rest.len() {
        let t = items[rest[i]].1;
        let n = rest[i..].iter().take_while(|&&r| items[r].1 == t).count();
        for h in 0..n / 2 {
            let (lead, follow) = (rest[i + h], rest[i + n - 1 - h]);
            let im = flat_image(sep.prob.layout(), items[lead].2);
            sep.move_item(items[follow].0, im);
        }
        i += n;
    }
}

/// Localized LNS destroy-repair: rip 5–14% of unlocked pieces near a colliding piece and reinsert greedily.
fn lns_disrupt(task: &MarkerTask, sep: &mut Separator) {
    let n_total = sep.prob.layout().placed_items().len();
    if n_total < 4 { return; }
    let unlocked: Vec<PItemKey> = sep.prob.layout().placed_items().keys()
        .filter(|k| !sep.frozen.contains(k))
        .collect();
    if unlocked.len() < 3 { return; }

    let worst = unlocked.iter().copied()
        .max_by(|a, b| sep.ct.get_loss(*a).total_cmp(&sep.ct.get_loss(*b)))
        .unwrap();
    let pick = if sep.ct.get_loss(worst) > 0.0 && sep.rng.random_bool(0.65) {
        worst
    } else {
        unlocked[sep.rng.random_range(0..unlocked.len())]
    };
    let (cx, cy) = sep.prob.layout().placed_items()[pick].d_transf().translation();
    let mut dists: Vec<(f32, PItemKey)> = unlocked.iter().map(|&k| {
        let t = sep.prob.layout().placed_items()[k].d_transf().translation();
        ((t.0 - cx).hypot(t.1 - cy), k)
    }).collect();
    dists.sort_by(|a, b| a.0.total_cmp(&b.0));

    let m = ((unlocked.len() as f32 * sep.rng.random_range(0.05..0.14)) as usize).clamp(2, 18.min(unlocked.len()));
    let strip_w = sep.prob.strip_width();
    let strip_h = (task.w_fabric - 2.0 * task.pad_shift()) as f32;
    let mut pks = Vec::with_capacity(m);
    for (_, k) in dists.into_iter().take(m) {
        let idx = sep.prob.layout().placed_items()[k].item().idx();
        let item = &task.marker_items[idx].item;
        let raw_dt = DTransformation::new(
            sep.rng.random_range(0.0..std::f32::consts::TAU),
            (sep.rng.random_range(0.0..strip_w), sep.rng.random_range(0.0..strip_h)),
        );
        let dt = convert_sample_to_closest_feasible(raw_dt, item);
        pks.push(sep.move_item(k, dt));
    }
    pks.sort_by(|a, b| {
        let fa = sep.prob.layout().placed_items()[*a].item().area();
        let fb = sep.prob.layout().placed_items()[*b].item().area();
        fb.total_cmp(&fa)
    });
    for pk in pks {
        let idx = sep.prob.layout().placed_items()[pk].item().idx();
        let item = &task.marker_items[idx].item;
        let mut sc = sep.config.sample_config;
        sc.n_container_samples = 220;
        sc.n_focussed_samples = 0;
        let mut r = Xoshiro256PlusPlus::seed_from_u64(sep.rng.random());
        if let (Some((dt, _)), _) = search_item(sep.prob.layout(), item, pk, &sep.ct, sc, &mut r) {
            sep.move_item(pk, dt);
        }
    }
}

struct WorkerResult {
    pcs: Vec<ExactPiece>,
    set_ids: Vec<usize>,
    length_mm: f64,
    sparrow_len_mm: f64,
    max_viol_mm: f64,
}

#[derive(Clone, Copy)]
enum SearchProfile {
    FastFail, // Aggressive fast-fail restarts: 25/25/3, iter=40, strike=1
    Balanced, // Middle ground for narrow/concave geometry: 35/25/3, iter=75, strike=2
    Thorough, // Patient deep separation for large/constrained layouts: 50/25/3, iter=120, strike=3
}

impl SearchProfile {
    fn from_arg(s: &str, wid: usize) -> Self {
        match s {
            "fast_fail" | "fast" | "coherent" | "all_zero" => Self::FastFail,
            "balanced" | "bal" => Self::Balanced,
            "thorough" | "deep" => Self::Thorough,
            _ => match wid % 4 {
                0 | 1 => Self::FastFail,
                2 => Self::Balanced,
                _ => Self::Thorough,
            },
        }
    }
}

fn run_single_worker(
    task: &MarkerTask,
    stitch_blocks: Option<&[StitchBlock]>,
    allow_stitch_flip: bool,
    worker_id: usize,
    seed: u64,
    budget_sec: f32,
    stale_sec: Option<f32>,
    profile: SearchProfile,
    sym_arg: bool,
) -> Result<WorkerResult> {
    let _sym_guard = SymGuard;
    sparrow::optimizer::worker::FLAT_SYM.set(false);
    let t0 = Instant::now();
    let has_locked = !task.locked.is_empty();
    let use_stitch = stitch_blocks.is_some() && !has_locked;

    // Reserve time for exact-polygon 2-DOF LP2 compaction (keep sub-second Phase A runs lean!)
    let lp_reserve = if budget_sec <= 1.5 {
        (budget_sec * 0.16).clamp(0.10, 0.22)
    } else if task.total_pieces >= 160 {
        (budget_sec * 0.16).clamp(0.4, 2.5).min(budget_sec * 0.35)
    } else {
        (budget_sec * 0.12).clamp(0.25, 1.8).min(budget_sec * 0.35)
    };
    let search_budget = (budget_sec - lp_reserve).max(0.05);
    let expl_end = t0 + Duration::from_secs_f32(search_budget * 0.78);
    let cmpr_end = t0 + Duration::from_secs_f32(search_budget);
    let total_end = t0 + Duration::from_secs_f32(budget_sec);

    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let min_locked_x = task.locked.iter()
        .map(|lk| {
            let p = ExactPiece { shape_id: lk.shape_id, rot180: lk.rot180, t: lk.t, locked: true };
            p.world_bb(&task.exact_shapes)[2]
        })
        .fold(0.0f64, f64::max) as f32;

    let req_gap = task.min_gap_mm;
    let lp_gap = if req_gap > 0.0 { req_gap + 0.003 } else { 0.001 };
    let gap_jagua_extra = (2.0 * req_gap) as f32;
    let area_lb = (task.total_piece_area / task.w_fabric) as f32;
    let min_locked_jagua_w = min_locked_x + gap_jagua_extra;
    let width_lb = (area_lb + gap_jagua_extra).max(min_locked_jagua_w);

    // Build initial problem either via Seam-Zipping `--stitch` (0.0s LBF!) or Fast LBF!
    let plan: VariantPlan;
    let mut prob: SPProblem;
    let mut locked_pks: Vec<PItemKey> = vec![];
    let mut seam_xs: Vec<f32> = vec![];
    let mut sym = false;
    // Guaranteed exact floor from stitched sub-blocks so stitch NEVER degrades below L(A) + L(B)!
    let mut stitch_floor: Option<(Vec<ExactPiece>, Vec<usize>, f64)> = None;

    if use_stitch {
        let blks = stitch_blocks.unwrap();
        let (vp, jagua_pls, ex_pcs, ex_sids, init_w, seams) =
            task.build_stitched_start(blks, worker_id, allow_stitch_flip);
        let floor_len = ex_pcs.iter().map(|p| p.world_bb(&task.exact_shapes)[2]).fold(0.0f64, f64::max);
        let floor_viol = max_violation(&task.exact_shapes, &ex_pcs, task.w_fabric, floor_len, req_gap);
        if floor_viol < 5e-3 {
            stitch_floor = Some((ex_pcs, ex_sids, floor_len));
        }
        plan = vp;
        seam_xs = seams;
        prob = SPProblem::new(task.sp_instance(&plan, init_w))?;
        for (item_idx, d_transf) in jagua_pls {
            prob.place_item(SPPlacement { item_idx, d_transf });
        }
    } else {
        plan = task.variant_plan(worker_id);
        // The image of a type is itself when it may turn, else the same shape fixed the other way round
        // (one direction per set: a set at 0 degrees is paired with a set of the same size at 180).
        let pair: Option<Vec<usize>> = task.marker_items.iter().enumerate().map(|(i, m)| match m.fixed_rot180 {
            None => Some(i).filter(|_| plan.demands[i] % 2 == 0),
            Some(_) if plan.demands[i] == 0 => Some(i),
            Some(r) => task.marker_items.iter().position(|o| o.shape_id == m.shape_id && o.fixed_rot180 == Some(!r))
                .filter(|&j| plan.demands[j] == plan.demands[i]),
        }).collect();
        sym = sym_arg && !has_locked && pair.is_some();
        let pair = pair.unwrap_or_default();
        sparrow::optimizer::worker::FLAT_PAIR.with(|p| *p.borrow_mut() = if sym { pair.clone() } else { vec![] });
        sparrow::optimizer::worker::FLAT_SYM.set(sym);
        let init_w = (area_lb * 1.55 + gap_jagua_extra).max(min_locked_jagua_w + 50.0).max(500.0 + gap_jagua_extra);
        // Fast LBF: 10x faster startup on big markers (100 samples + 1 coord descent instead of 1000 + 3!)
        let lbf_cfg = if task.total_pieces <= 45 {
            SampleConfig { n_container_samples: 250, n_focussed_samples: 0, n_coord_descents: 2 }
        } else {
            SampleConfig { n_container_samples: 100, n_focussed_samples: 0, n_coord_descents: 1 }
        };
        if sym {
            // Pack half the pieces via LBF, then mirror 180° about strip center for the other half!
            let mut hd: Vec<usize> = plan.demands.iter().map(|d| d / 2).collect();
            for i in 0..hd.len() { // two fixed directions: a random share of each goes to the first half
                let (j, d) = (pair[i], plan.demands[i]);
                if i < j { let k = rng.random_range(0..=d); hd[i] = k; hd[j] = d - k; }
            }
            let hp = VariantPlan { sets: plan.sets.clone(), demands: hd };
            let half = LBFBuilder::new(
                task.sp_instance(&hp, (init_w * 0.55 + gap_jagua_extra * 0.5).max(300.0 + gap_jagua_extra)),
                Xoshiro256PlusPlus::seed_from_u64(rng.random()),
                lbf_cfg,
            )?.construct()?.prob;
            let a: Vec<(usize, DTransformation)> = half.layout().placed_items().values()
                .map(|p| (p.item().idx(), p.d_transf()))
                .collect();
            prob = SPProblem::new(task.sp_instance(&plan, half.strip_width() * 2.0 + 0.1))?;
            for (item_idx, d_transf) in a {
                prob.place_item(SPPlacement { item_idx, d_transf });
                let im = sparrow::optimizer::worker::flat_image(prob.layout(), d_transf);
                prob.place_item(SPPlacement { item_idx: pair[item_idx], d_transf: im });
            }
        } else {
            let mut lbf = LBFBuilder::new(
                task.sp_instance(&plan, init_w),
                Xoshiro256PlusPlus::seed_from_u64(rng.random()),
                lbf_cfg,
            )?;
            for lk in &task.locked {
                let pk = lbf.prob.place_item(SPPlacement {
                    item_idx: lk.marker_item_idx,
                    d_transf: lk.d_transf,
                });
                locked_pks.push(pk);
            }
            prob = lbf.construct()?.prob;
        }
        if has_locked && prob.strip_width() < min_locked_jagua_w {
            let _ = prob.change_strip_width(min_locked_jagua_w + 1.0);
        }
    }

    let mut cfg = DEFAULT_SPARROW_CONFIG.expl_cfg;
    cfg.separator_config.n_workers = 1;
    cfg.separator_config.log_level = log::Level::Error;
    // Multi-hyperparameter exploration portfolio (prevents overfitting to any single dataset geometry!)
    match profile {
        SearchProfile::FastFail => {
            cfg.separator_config.sample_config.n_container_samples = 25;
            cfg.separator_config.sample_config.n_focussed_samples = 25;
            cfg.separator_config.sample_config.n_coord_descents = 3;
            cfg.separator_config.iter_no_imprv_limit = 40;
            cfg.separator_config.strike_limit = 1;
        }
        SearchProfile::Balanced => {
            cfg.separator_config.sample_config.n_container_samples = 35;
            cfg.separator_config.sample_config.n_focussed_samples = 25;
            cfg.separator_config.sample_config.n_coord_descents = 3;
            cfg.separator_config.iter_no_imprv_limit = 75;
            cfg.separator_config.strike_limit = 2;
        }
        SearchProfile::Thorough => {
            cfg.separator_config.sample_config.n_container_samples = 50;
            cfg.separator_config.sample_config.n_focussed_samples = 25;
            cfg.separator_config.sample_config.n_coord_descents = 3;
            cfg.separator_config.iter_no_imprv_limit = 120;
            cfg.separator_config.strike_limit = 3;
        }
    }

    let mut sep = Separator::new(prob, Xoshiro256PlusPlus::seed_from_u64(rng.random()), cfg.separator_config);
    if !locked_pks.is_empty() {
        sep.freeze(locked_pks.clone());
    }

    let mut listener = DummySolListener;
    let expl_term = DeadlineTerm { end: expl_end };

    // For stitched starts, resolve any tiny residual CD grazing loss quickly before shrinking
    if use_stitch && sep.ct.get_total_loss() > 0.0 {
        let init_sep_dl = Instant::now() + Duration::from_secs_f32((search_budget * 0.15).min(1.5));
        let init_term = DeadlineTerm { end: init_sep_dl.min(expl_end) };
        let (s0, ct0) = sep.separate(&init_term, &mut listener);
        if ct0.get_total_loss() == 0.0 {
            sep.rollback(&s0, Some(&ct0));
        } else {
            // Try a tiny right-wall pad and separate
            let cur_w = sep.prob.strip_width();
            let _ = sep.change_strip_width(cur_w * (1.0 + warm_step()), Some(cur_w));
            let (s1, ct1) = sep.separate(&init_term, &mut listener);
            if ct1.get_total_loss() == 0.0 {
                sep.rollback(&s1, Some(&ct1));
            }
            // A start with real overlaps (a layout dressed in another size): give it room until it comes apart,
            // the search presses it together again.
            for f in [1.004f32, 1.01, 1.02, 1.04, 1.07, 1.11, 1.16] {
                if sep.ct.get_total_loss() == 0.0 || Instant::now() >= expl_end { break; }
                let (w, at) = (sep.prob.strip_width(), sep.rng.random_range(0.25f32..0.75));
                if sep.change_strip_width(cur_w * f, Some(w * at)).is_err() { break; }
                let end = (Instant::now() + Duration::from_secs_f32(search_budget * 0.10)).min(expl_end);
                let (s2, ct2) = sep.separate(&DeadlineTerm { end }, &mut listener);
                sep.rollback(&s2, Some(&ct2));
            }
        }
    }

    let mut best_sol: SPSolution = sep.prob.save();
    let mut best_feasible = sep.ct.get_total_loss() == 0.0;
    let mut best_width = best_sol.strip_width();
    let mut last_improv = Instant::now();

    // Stage 2: Seam-Targeted + Adaptive Shrink + Sparrow GLS Exploration + Swap/LNS hybrid
    let mut step = if use_stitch { warm_step() } else { 0.015f32 };
    let mut current_width = best_width;
    let mut infeas_pool: Vec<(SPSolution, f32)> = vec![];
    let mut fail_streak = 0usize;
    let mut seam_step_idx = 0usize;

    let pick_split = |seam_xs: &mut [f32], seam_idx: &mut usize, cur_w: f32, next_w: f32, has_locked: bool| -> Option<f32> {
        if has_locked {
            return Some(cur_w);
        }
        // First 10 shrink steps target the internal seam(s) directly so A & B zip together cleanly!
        if !seam_xs.is_empty() && *seam_idx < 10 {
            let k = *seam_idx % seam_xs.len();
            let sx = seam_xs[k].clamp(cur_w * 0.1, cur_w * 0.9);
            let delta = cur_w - next_w;
            for x in seam_xs.iter_mut().skip(k + 1) {
                *x = (*x - delta).max(0.0);
            }
            seam_xs[k] = (seam_xs[k] - 0.5 * delta).max(0.0);
            *seam_idx += 1;
            return Some(sx);
        }
        None
    };

    // Immediately try first shrink
    let first_next = (current_width * (1.0 - step)).max(width_lb);
    if best_feasible && first_next < current_width && Instant::now() < expl_end {
        let split = pick_split(&mut seam_xs, &mut seam_step_idx, current_width, first_next, has_locked);
        if sep.change_strip_width(first_next, split).is_ok() {
            current_width = first_next;
        }
    }

    while !expl_term.kill() {
        if let Some(st) = stale_sec {
            if best_feasible && last_improv.elapsed().as_secs_f32() >= st && fail_streak >= 6 {
                break;
            }
        }
        let (cand_sol, ct_snap) = sep.separate(&expl_term, &mut listener);
        let loss = ct_snap.get_total_loss();
        if loss == 0.0 {
            if !best_feasible || current_width < best_width - 1e-3 {
                best_feasible = true;
                best_width = current_width;
                best_sol = cand_sol;
                last_improv = Instant::now();
            }
            infeas_pool.clear();
            fail_streak = 0;
            let next_w = (current_width * (1.0 - step)).max(width_lb);
            if next_w >= current_width - 1e-3 { break; }
            let split = pick_split(&mut seam_xs, &mut seam_step_idx, current_width, next_w, has_locked);
            if sep.change_strip_width(next_w, split).is_err() { break; }
            current_width = next_w;
        } else {
            fail_streak += 1;
            if step > 0.0012 && fail_streak >= 2 && best_feasible {
                step = (step * 0.5).max(0.001);
                infeas_pool.clear();
                fail_streak = 0;
                let next_w = (best_width * (1.0 - step)).max(width_lb);
                if sep.change_strip_width(best_width, if has_locked { Some(best_width) } else { None }).is_ok() {
                    sep.rollback(&best_sol, None);
                    let split = pick_split(&mut seam_xs, &mut seam_step_idx, best_width, next_w, has_locked);
                    if next_w < best_width - 1e-3 && sep.change_strip_width(next_w, split).is_ok() {
                        current_width = next_w;
                        continue;
                    }
                }
            }
            match infeas_pool.binary_search_by(|(_, o)| o.total_cmp(&loss)) {
                Ok(i) | Err(i) => infeas_pool.insert(i, (cand_sol, loss)),
            }
            if infeas_pool.len() > 24 { infeas_pool.truncate(24); }
            let dist = Normal::new(0.0f32, 0.25f32).unwrap();
            let s: f32 = dist.sample(&mut sep.rng).abs().min(0.999);
            let idx = (s * infeas_pool.len() as f32) as usize;
            let chosen = infeas_pool[idx].0.clone();
            sep.rollback(&chosen, None);
            let before: Vec<(usize, DTransformation)> = if sym {
                sep.prob.layout().placed_items().values().map(|p| (p.item().idx(), p.d_transf())).collect()
            } else {
                vec![]
            };
            if fail_streak % 3 == 0 {
                lns_disrupt(task, &mut sep);
            } else {
                disrupt_solution(&mut sep, &cfg);
            }
            if sym {
                restore_symmetry(&mut sep, &before);
            }
        }
    }

    // Release 180° symmetry for Stage 3 Fine Compression & Stage 4 LP2 so final squeeze can break symmetry!
    sparrow::optimizer::worker::FLAT_SYM.set(false);

    // Stage 3: Fine Compression Phase (keep fast 25/25 worker sampling for 2x more shrink steps;
    // empirically verified +0.55% over 50/25 in paired 25s A/B test across 228 & 9968!)
    let cmpr_term = DeadlineTerm { end: cmpr_end };
    sep.config.iter_no_imprv_limit = if search_budget < 8.0 { 60 } else { 100 };
    sep.config.strike_limit = if search_budget < 8.0 { 3 } else { 4 };
    let mut r_shrink = 0.0025f32;
    let mut cmpr_improv = Instant::now();
    while best_feasible && !cmpr_term.kill() && r_shrink >= 0.0001 {
        if let Some(st) = stale_sec {
            if cmpr_improv.elapsed().as_secs_f32() >= (st * 0.5).max(2.0) {
                break;
            }
        }
        let next_w = best_width * (1.0 - r_shrink);
        if next_w < width_lb || next_w >= best_width - 1e-3 { break; }
        let split_reset = if has_locked { Some(best_width) } else { None };
        if sep.change_strip_width(best_width, split_reset).is_err() { break; }
        sep.rollback(&best_sol, None);
        let split = if has_locked {
            Some(best_width)
        } else {
            Some(sep.rng.random_range(0.0..best_width))
        };
        if sep.change_strip_width(next_w, split).is_err() { break; }
        let (comp_sol, ct_snap) = sep.separate(&cmpr_term, &mut listener);
        if ct_snap.get_total_loss() == 0.0 {
            best_width = next_w;
            best_sol = comp_sol;
            cmpr_improv = Instant::now();
        } else {
            r_shrink *= 0.65;
        }
    }

    // Extract unlocked placements from `best_sol`
    let mut unlocked_pls: Vec<(usize, DTransformation)> = Vec::with_capacity(task.total_pieces);
    let mut locked_remaining: Vec<(usize, DTransformation)> = task.locked.iter().map(|lk| (lk.marker_item_idx, lk.d_transf)).collect();
    for pi in best_sol.layout_snapshot().placed_items().values() {
        let idx = pi.item().idx();
        let dt = pi.d_transf();
        if let Some(pos) = locked_remaining.iter().position(|&(li, ldt)| {
            li == idx
                && (ldt.translation().0 - dt.translation().0).abs() < 1e-2
                && (ldt.translation().1 - dt.translation().1).abs() < 1e-2
                && (ldt.rotation().cos() - dt.rotation().cos()).abs() < 1e-2
        }) {
            locked_remaining.swap_remove(pos);
        } else {
            unlocked_pls.push((idx, dt));
        }
    }

    let (raw_pcs, set_ids) = task.assign_exact_pieces(&plan, &unlocked_pls);
    let raw_len = raw_pcs.iter().map(|p| p.world_bb(&task.exact_shapes)[2]).fold(0.0f64, f64::max);
    let raw_viol = max_violation(&task.exact_shapes, &raw_pcs, task.w_fabric, raw_len, req_gap);

    // Stage 4: Exact-polygon 2-DOF banded Cholesky LP compaction (gap = req_gap + margin, pad = 0.001 mm)
    let lp_dl = total_end.max(Instant::now() + Duration::from_millis(250));
    let (mut best_pcs, mut best_sids, mut best_len, mut best_viol) = if best_feasible && raw_viol < 5e-2 {
        let (sq_pcs, sq_len) = squeeze_exact(&task.exact_shapes, &raw_pcs, task.w_fabric, lp_gap, 0.001, seed.wrapping_add(997), lp_dl);
        let sq_viol = max_violation(&task.exact_shapes, &sq_pcs, task.w_fabric, sq_len, req_gap);
        if sq_viol < 2e-3 && (sq_len <= raw_len + 1e-3 || raw_viol >= 2e-3) {
            (sq_pcs, set_ids.clone(), sq_len, sq_viol)
        } else if raw_viol < 2e-3 {
            let mut pcs = raw_pcs;
            if !has_locked {
                let min_x = pcs.iter().map(|p| p.world_bb(&task.exact_shapes)[0]).fold(f64::MAX, f64::min);
                if min_x.is_finite() && min_x > 1e-6 {
                    for p in &mut pcs { p.t[0] -= min_x; }
                }
            }
            let len = pcs.iter().map(|p| p.world_bb(&task.exact_shapes)[2]).fold(0.0f64, f64::max);
            (pcs, set_ids.clone(), len, raw_viol)
        } else {
            (vec![], vec![], f64::INFINITY, f64::INFINITY)
        }
    } else {
        (vec![], vec![], f64::INFINITY, f64::INFINITY)
    };

    // Monotonicity guarantee for `--stitch`: also check LP2 directly on the stitched floor!
    if let Some((fl_pcs, fl_sids, fl_len)) = stitch_floor {
        let fl_dl = Instant::now() + Duration::from_millis(800);
        let (sq_fl, sq_fl_len) = squeeze_exact(&task.exact_shapes, &fl_pcs, task.w_fabric, lp_gap, 0.001, seed.wrapping_add(1337), fl_dl);
        let sq_fl_viol = max_violation(&task.exact_shapes, &sq_fl, task.w_fabric, sq_fl_len, req_gap);
        if sq_fl_viol < 2e-3 && sq_fl_len < best_len {
            best_pcs = sq_fl;
            best_sids = fl_sids;
            best_len = sq_fl_len;
            best_viol = sq_fl_viol;
        } else if fl_len < best_len {
            let fl_viol = max_violation(&task.exact_shapes, &fl_pcs, task.w_fabric, fl_len, req_gap);
            if fl_viol < 2e-3 {
                best_pcs = fl_pcs;
                best_sids = fl_sids;
                best_len = fl_len;
                best_viol = fl_viol;
            }
        }
    }

    if best_viol < 2e-3 && !best_pcs.is_empty() {
        return Ok(WorkerResult {
            pcs: best_pcs,
            set_ids: best_sids,
            length_mm: best_len,
            sparrow_len_mm: raw_len.min(best_len + 1e9),
            max_viol_mm: best_viol,
        });
    }

    // Ultra-safe fallback: exact f64 shelf packer
    let (sh_pcs, sh_sids, sh_len) = task.exact_shelves(&plan);
    let sh_viol = max_violation(&task.exact_shapes, &sh_pcs, task.w_fabric, sh_len, req_gap);
    Ok(WorkerResult {
        pcs: sh_pcs,
        set_ids: sh_sids,
        length_mm: sh_len,
        sparrow_len_mm: raw_len,
        max_viol_mm: sh_viol,
    })
}

fn main() -> Result<()> {
    let args: Vec<String> = std::env::args().collect();
    anyhow::ensure!(
        args.len() >= 2,
        "usage: finals-nest <input.json> --ratio '{{\"S\":1}}' [--mode free_180|set_one_way|all_one_way] [--time 10] [--stale-sec 4] [--threads 4] [--seed 1] [--marker-id 1] [--spreads '[1]'] [--piece-angles '{{}}'] [--locked locked.json] [--stitch a.json,b.json] [--out out.json]"
    );
    let get = |k: &str| -> Option<String> {
        args.iter().position(|x| x == k).and_then(|i| args.get(i + 1)).cloned()
    };

    let t0 = Instant::now();
    #[cfg(feature = "simd")]
    sparrow::eval::fast::ON.store(true, Ordering::Relaxed);
    sparrow::sample::QUICK.store(true, Ordering::Relaxed);
    sparrow::sample::OPT.store(true, Ordering::Relaxed);

    let input_path = &args[1];
    let raw: RawInput = serde_json::from_str(&std::fs::read_to_string(input_path).with_context(|| format!("reading {input_path}"))?)?;
    let requested_mode = OrientMode::parse(&get("--mode").unwrap_or_else(|| "free_180".into()))?;
    let time_sec: f32 = get("--time").unwrap_or_else(|| "8.0".into()).parse()?;
    let stale_sec: Option<f32> = get("--stale-sec").and_then(|s| s.parse().ok());
    let threads: usize = get("--threads").unwrap_or_else(|| "4".into()).parse::<usize>()?.max(1);
    let seed: u64 = get("--seed").unwrap_or_else(|| "1".into()).parse()?;
    let marker_id: usize = get("--marker-id").unwrap_or_else(|| "1".into()).parse()?;
    let spreads: Vec<usize> = match get("--spreads") {
        Some(s) => serde_json::from_str(&s)?,
        None => vec![1],
    };
    let ratio: BTreeMap<String, usize> = match get("--ratio") {
        Some(s) => serde_json::from_str(&s)?,
        None => raw.order.iter().filter(|&(_, &v)| v > 0).map(|(k, _)| (k.clone(), 1usize)).collect(),
    };
    let piece_angles: HashMap<String, i32> = match get("--piece-angles") {
        Some(s) => serde_json::from_str(&s)?,
        None => HashMap::new(),
    };
    let locked_in: Vec<LockedInput> = match get("--locked") {
        Some(p) => serde_json::from_str(&std::fs::read_to_string(&p)?)?,
        None => vec![],
    };
    let stitch_paths: Vec<String> = match get("--stitch") {
        Some(s) => s.split(',').map(|x| x.trim().to_string()).filter(|x| !x.is_empty()).collect(),
        None => vec![],
    };
    let profile_arg = get("--profile").unwrap_or_else(|| "auto".into());
    let min_gap_mm: f64 = get("--min-gap").and_then(|s| s.parse::<f64>().ok()).unwrap_or(0.0).max(0.0);
    if let Some(w) = get("--warm-step") {
        let w: f32 = w.parse()?;
        anyhow::ensure!(w > 0.0 && w < 0.2, "--warm-step must be between 0 and 0.2");
        let _ = WARM_STEP.set(w);
    }
    // --symmetry on|off|mix: 180-degree symmetric search for even piece counts (free_180) or even set counts per size (set_one_way)
    let sym_arg = get("--symmetry")
        .or_else(|| std::env::var("SPADE_SYMMETRY").ok())
        .unwrap_or_else(|| "off".into());
    let out_path = get("--out");

    // Set-Coherent Free180 seed (`--profile coherent`): on deeply concave/asymmetric garments
    // (e.g., flared dresses), head-to-toe set-coherent 0°/180° layouts are a 100% valid Free180
    // subset and escape per-piece LBF traps; subsequent `--stitch` warm-starts unlock free flips!
    let total_sets_req: usize = ratio.values().sum();
    let use_coherent_set = profile_arg == "coherent"
        && requested_mode == OrientMode::Free180
        && piece_angles.is_empty()
        && locked_in.is_empty()
        && stitch_paths.is_empty()
        && total_sets_req >= 2;
    let mode = if use_coherent_set { OrientMode::SetOneWay } else { requested_mode };

    let task = MarkerTask::build(&raw, &ratio, mode, &piece_angles, &locked_in, min_gap_mm)?;
    let stitch_blocks: Option<Vec<StitchBlock>> = if !stitch_paths.is_empty() && locked_in.is_empty() {
        Some(task.parse_stitch_blocks(&stitch_paths)?)
    } else {
        None
    };
    let allow_stitch_flip = piece_angles.is_empty();

    // Only activate lazy NFP180 tables when core-seconds (`time_sec * threads >= 3.5`) are large
    // enough to amortize cold grid construction! On sub-second 1-thread screening runs, pure AVX2
    // SIMD `FastEvaluator` avoids cold grid build and runs +2.5% to +5.3% denser in <1s!
    #[cfg(feature = "simd")]
    {
        let force_nfp = std::env::var("NFP").ok();
        let enable_nfp = match force_nfp.as_deref() {
            Some("0") => false,
            Some("1") => true,
            _ => (time_sec * threads as f32) >= 3.5,
        };
        if enable_nfp {
            let shapes: Vec<_> = task.marker_items.iter().map(|m| m.item.shape_cd().as_ref()).collect();
            let cells: f64 = if shapes.len() <= 32 { 2048.0 } else if shapes.len() <= 96 { 1024.0 } else { 512.0 };
            if let Some(tab) = sparrow::eval::nfp45::Tables::new(&shapes, cells) {
                let _ = sparrow::eval::nfp45::TAB.set(tab);
            }
        }
    }

    let results: Vec<WorkerResult> = std::thread::scope(|s| {
        let task_ref = &task;
        let sb_ref = stitch_blocks.as_deref();
        let prof_str = profile_arg.as_str();
        let sym_str = sym_arg.as_str();
        let handles: Vec<_> = (0..threads)
            .map(|wid| {
                let wseed = seed.wrapping_mul(10007).wrapping_add(wid as u64 * 997 + 1);
                let wprof = SearchProfile::from_arg(prof_str, wid);
                let wsym = match sym_str {
                    "on" => true,
                    "mix" => (wseed >> 1) % 4 != 0,
                    _ => false,
                };
                // Hybrid multi-thread warm-start + seed-diversified SetOneWay & seam-flip variants:
                // - 1T SetOneWay uses alternating/size-grouped 0/180 variants (% 4) so Stage 1 LP
                //   screening is never poisoned by all-0° on flared garments (H4/H8); explicit
                //   `--profile all_zero` (or last thread of >=3T polish) tries all-0° safely!
                let fresh_var = if prof_str == "all_zero" && mode == OrientMode::SetOneWay {
                    4
                } else if threads >= 3 && mode == OrientMode::SetOneWay && !use_coherent_set && wid == threads - 1 {
                    4
                } else {
                    wid.wrapping_add(seed as usize) % 4
                };
                let (w_sb, w_variant) = match sb_ref {
                    Some(blks) if blks.len() == 1 && threads >= 2 => {
                        if wid % 2 == 0 { (Some(blks), wid / 2) } else { (None, fresh_var) }
                    }
                    Some(blks) if blks.len() >= 2 && threads >= 4 && wid == threads - 1 => {
                        (None, fresh_var)
                    }
                    Some(blks) => (Some(blks), wid.wrapping_add(seed as usize)),
                    None => (None, fresh_var),
                };
                s.spawn(move || run_single_worker(task_ref, w_sb, allow_stitch_flip, w_variant, wseed, time_sec, stale_sec, wprof, wsym))
            })
            .collect();
        handles.into_iter().filter_map(|h| h.join().ok().and_then(|r| r.ok())).collect()
    });

    let best = results.into_iter()
        .min_by(|a, b| a.length_mm.total_cmp(&b.length_mm))
        .unwrap_or_else(|| {
            let plan = task.variant_plan(0);
            let (pcs, set_ids, len) = task.exact_shelves(&plan);
            let viol = max_violation(&task.exact_shapes, &pcs, task.w_fabric, len, task.min_gap_mm);
            WorkerResult { pcs, set_ids, length_mm: len, sparrow_len_mm: len, max_viol_mm: viol }
        });

    let out_json = task.to_official_json(marker_id, &spreads, &best.pcs, &best.set_ids);
    if let Some(p) = out_path {
        std::fs::write(&p, serde_json::to_string(&out_json)?)?;
    }

    let util_pct = (task.total_piece_area / (best.length_mm * task.w_fabric)) * 100.0;
    let telem = SolveTelemetry {
        valid_exact: best.max_viol_mm < 5e-3,
        length_mm: (best.length_mm * 1000.0).round() / 1000.0,
        util_pct: (util_pct * 10000.0).round() / 10000.0,
        piece_area_mm2: (task.total_piece_area * 100.0).round() / 100.0,
        w_fabric: task.w_fabric,
        n_pieces: task.total_pieces,
        n_sets: task.ratio.values().sum(),
        mode: requested_mode.as_str().into(),
        sparrow_len_mm: (best.sparrow_len_mm * 1000.0).round() / 1000.0,
        squeezed_mm: ((best.sparrow_len_mm - best.length_mm) * 1000.0).round() / 1000.0,
        max_viol_mm: (best.max_viol_mm * 100000.0).round() / 100000.0,
        sec: (t0.elapsed().as_secs_f64() * 1000.0).round() / 1000.0,
    };
    println!("{}", serde_json::to_string(&telem)?);
    Ok(())
}
