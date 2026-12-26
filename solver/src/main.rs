//! IT Hackathon 2026 Finals — 0°/180° Strip-Packing Marker Solver (`finals-nest`).
//!
//! Combines our vendored AVX2 SIMD Sparrow GLS separator + 2-angle lazy NFP tables
//! (`nfp45` extended to 256 types) + adaptive fast-shrink / Swap+LNS exploration +
//! exact-polygon 2-DOF banded Cholesky LP compaction (`lp2`) with zero knife gap.
mod lp2;
mod model;

use anyhow::{Context, Result};
use jagua_rs::entities::PItemKey;
use jagua_rs::geometry::DTransformation;
use jagua_rs::probs::spp::entities::{SPPlacement, SPSolution};
use jagua_rs::Instant;
use lp2::{max_violation, squeeze_exact, ExactPiece};
use model::{LockedInput, MarkerTask, OrientMode, RawInput, SolveTelemetry, PAD_CD};
use rand::rngs::Xoshiro256PlusPlus;
use rand::{RngExt, SeedableRng};
use rand_distr::{Distribution, Normal};
use sparrow::config::DEFAULT_SPARROW_CONFIG;
use sparrow::consts::LBF_SAMPLE_CONFIG;
use sparrow::optimizer::explore::disrupt_solution;
use sparrow::optimizer::lbf::LBFBuilder;
use sparrow::optimizer::separator::Separator;
use sparrow::sample::search::search_item;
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
    let strip_h = (task.w_fabric - 2.0 * PAD_CD) as f32;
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
    // Largest convex hull first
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

fn run_single_worker(
    task: &MarkerTask,
    worker_id: usize,
    seed: u64,
    budget_sec: f32,
) -> Result<WorkerResult> {
    let t0 = Instant::now();
    let plan = task.variant_plan(worker_id);

    // Reserve 12% of time (clamped 0.25s..2.0s) for exact-polygon 2-DOF LP2 compaction
    let lp_reserve = (budget_sec * 0.12).clamp(0.25, 2.0).min(budget_sec * 0.35);
    let search_budget = (budget_sec - lp_reserve).max(0.05);
    let expl_end = t0 + Duration::from_secs_f32(search_budget * 0.78);
    let cmpr_end = t0 + Duration::from_secs_f32(search_budget);
    let total_end = t0 + Duration::from_secs_f32(budget_sec);

    let mut rng = Xoshiro256PlusPlus::seed_from_u64(seed);
    let has_locked = !task.locked.is_empty();
    let min_locked_x = task.locked.iter()
        .map(|lk| {
            let p = ExactPiece { shape_id: lk.shape_id, rot180: lk.rot180, t: lk.t, locked: true };
            p.world_bb(&task.exact_shapes)[2]
        })
        .fold(0.0f64, f64::max) as f32;

    // Initial generous strip width estimate (~1.55x theoretical area lower bound)
    let area_lb = (task.total_piece_area / task.w_fabric) as f32;
    let init_w = (area_lb * 1.55).max(min_locked_x + 50.0).max(500.0);

    // Stage 1: LBF construction (placing locked pieces first so unlocked pieces build around them!)
    let mut lbf = LBFBuilder::new(task.sp_instance(&plan, init_w), Xoshiro256PlusPlus::seed_from_u64(rng.random()), LBF_SAMPLE_CONFIG)?;
    let mut locked_pks: Vec<PItemKey> = Vec::with_capacity(task.locked.len());
    for lk in &task.locked {
        let pk = lbf.prob.place_item(SPPlacement {
            item_idx: lk.marker_item_idx,
            d_transf: lk.d_transf,
        });
        locked_pks.push(pk);
    }
    let lbf = lbf.construct()?;
    let mut prob = lbf.prob;
    if has_locked && prob.strip_width() < min_locked_x {
        let _ = prob.change_strip_width(min_locked_x + 1.0);
    }

    let mut cfg = DEFAULT_SPARROW_CONFIG.expl_cfg;
    cfg.separator_config.n_workers = 1;
    cfg.separator_config.log_level = log::Level::Error;
    // Tighter iter limits on short budgets so exploration completes many shrink/disrupt cycles
    if search_budget < 8.0 {
        cfg.separator_config.iter_no_imprv_limit = 90;
        cfg.separator_config.strike_limit = 2;
    } else if search_budget < 20.0 {
        cfg.separator_config.iter_no_imprv_limit = 140;
        cfg.separator_config.strike_limit = 3;
    }

    let mut sep = Separator::new(prob, Xoshiro256PlusPlus::seed_from_u64(rng.random()), cfg.separator_config);
    if !locked_pks.is_empty() {
        sep.freeze(locked_pks.clone());
    }

    let mut listener = DummySolListener;
    let mut best_sol: SPSolution = sep.prob.save();
    let mut best_width = best_sol.strip_width();
    let width_lb = area_lb.max(min_locked_x);

    // Stage 2: Adaptive Fast-Shrink + Sparrow GLS Exploration + Swap/LNS hybrid
    let mut step = 0.015f32; // start with brisk 1.5% shrinks, halve on first failure down to 0.1%
    let mut current_width = best_width;
    let mut infeas_pool: Vec<(SPSolution, f32)> = vec![];
    let mut fail_streak = 0usize;
    let expl_term = DeadlineTerm { end: expl_end };

    // Immediately try first shrink from LBF
    let first_next = (current_width * (1.0 - step)).max(width_lb);
    if first_next < current_width && Instant::now() < expl_end {
        let split = if has_locked { Some(current_width) } else { None };
        if sep.change_strip_width(first_next, split).is_ok() {
            current_width = first_next;
        }
    }

    while !expl_term.kill() {
        let (cand_sol, ct_snap) = sep.separate(&expl_term, &mut listener);
        let loss = ct_snap.get_total_loss();
        if loss == 0.0 {
            if current_width < best_width {
                best_width = current_width;
                best_sol = cand_sol;
            }
            infeas_pool.clear();
            fail_streak = 0;
            let next_w = (current_width * (1.0 - step)).max(width_lb);
            if next_w >= current_width - 1e-3 { break; }
            let split = if has_locked { Some(current_width) } else { None };
            if sep.change_strip_width(next_w, split).is_err() { break; }
            current_width = next_w;
        } else {
            fail_streak += 1;
            // During fast coarse warm-up, halve step immediately on first failure so we don't stall at an overly aggressive jump
            if step > 0.0012 && fail_streak >= 2 {
                step = (step * 0.5).max(0.001);
                infeas_pool.clear();
                fail_streak = 0;
                let next_w = (best_width * (1.0 - step)).max(width_lb);
                if sep.change_strip_width(best_width, if has_locked { Some(best_width) } else { None }).is_ok() {
                    sep.rollback(&best_sol, None);
                    if next_w < best_width - 1e-3 && sep.change_strip_width(next_w, if has_locked { Some(best_width) } else { None }).is_ok() {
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
            // Alternate Sparrow large-item Swap and localized LNS destroy-repair
            if fail_streak % 3 == 0 {
                lns_disrupt(task, &mut sep);
            } else {
                disrupt_solution(&mut sep, &cfg);
            }
        }
    }

    // Stage 3: Fine Compression Phase (random split_pos when unlocked, right-wall when locked)
    let cmpr_term = DeadlineTerm { end: cmpr_end };
    sep.config.iter_no_imprv_limit = if search_budget < 8.0 { 60 } else { 100 };
    sep.config.strike_limit = if search_budget < 8.0 { 3 } else { 4 };
    let mut r_shrink = 0.0025f32;
    while !cmpr_term.kill() && r_shrink >= 0.0001 {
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
        } else {
            r_shrink *= 0.65;
        }
    }

    // Extract unlocked placements from `best_sol` (excluding locked items if any)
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
    let raw_viol = max_violation(&task.exact_shapes, &raw_pcs, task.w_fabric, raw_len, 0.0);

    // Stage 4: Exact-polygon 2-DOF banded Cholesky LP compaction (gap = 0.001 mm, pad = 0.001 mm!)
    let (sq_pcs, sq_len) = squeeze_exact(
        &task.exact_shapes,
        &raw_pcs,
        task.w_fabric,
        0.001,
        0.001,
        seed.wrapping_add(997),
        total_end,
    );
    let sq_viol = max_violation(&task.exact_shapes, &sq_pcs, task.w_fabric, sq_len, 0.0);

    // Stage 5: Pick the best 100%-verified exact f64 result (< 0.002 mm viol; spec allows 0.01 mm)
    if sq_viol < 2e-3 && (sq_len <= raw_len + 1e-3 || raw_viol >= 2e-3) {
        return Ok(WorkerResult {
            pcs: sq_pcs,
            set_ids,
            length_mm: sq_len,
            sparrow_len_mm: raw_len,
            max_viol_mm: sq_viol,
        });
    }
    if raw_viol < 2e-3 {
        let mut pcs = raw_pcs;
        if !has_locked {
            let min_x = pcs.iter().map(|p| p.world_bb(&task.exact_shapes)[0]).fold(f64::MAX, f64::min);
            if min_x.is_finite() && min_x > 1e-6 {
                for p in &mut pcs { p.t[0] -= min_x; }
            }
        }
        let len = pcs.iter().map(|p| p.world_bb(&task.exact_shapes)[2]).fold(0.0f64, f64::max);
        return Ok(WorkerResult {
            pcs,
            set_ids,
            length_mm: len,
            sparrow_len_mm: raw_len,
            max_viol_mm: raw_viol,
        });
    }
    // Ultra-safe fallback: exact f64 shelf packer
    let (sh_pcs, sh_sids, sh_len) = task.exact_shelves(&plan);
    let sh_viol = max_violation(&task.exact_shapes, &sh_pcs, task.w_fabric, sh_len, 0.0);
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
    anyhow::ensure!(args.len() >= 2, "usage: finals-nest <input.json> --ratio '{{\"S\":1}}' [--mode free_180|set_one_way|all_one_way] [--time 10] [--threads 4] [--seed 1] [--marker-id 1] [--spreads '[1]'] [--piece-angles '{{}}'] [--locked locked.json] [--out out.json]");
    let get = |k: &str| -> Option<String> {
        args.iter().position(|x| x == k).and_then(|i| args.get(i + 1)).cloned()
    };

    let t0 = Instant::now();
    // Enable AVX2 SIMD fast evaluator + opt fast paths
    #[cfg(feature = "simd")]
    sparrow::eval::fast::ON.store(true, Ordering::Relaxed);
    sparrow::sample::QUICK.store(true, Ordering::Relaxed);
    sparrow::sample::OPT.store(true, Ordering::Relaxed);

    let input_path = &args[1];
    let raw: RawInput = serde_json::from_str(&std::fs::read_to_string(input_path).with_context(|| format!("reading {input_path}"))?)?;
    let mode = OrientMode::parse(&get("--mode").unwrap_or_else(|| "free_180".into()))?;
    let time_sec: f32 = get("--time").unwrap_or_else(|| "8.0".into()).parse()?;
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
    let out_path = get("--out");

    let task = MarkerTask::build(&raw, &ratio, mode, &piece_angles, &locked_in)?;

    // Build shared lazy 2-angle (0°/180°) NFP tables across all threads (supports up to 256 buckets!)
    #[cfg(feature = "simd")]
    if std::env::var("NFP").map_or(true, |v| v != "0") {
        let shapes: Vec<_> = task.marker_items.iter().map(|m| m.item.shape_cd().as_ref()).collect();
        let cells: f64 = if shapes.len() <= 32 { 2048.0 } else if shapes.len() <= 96 { 1024.0 } else { 512.0 };
        if let Some(tab) = sparrow::eval::nfp45::Tables::new(&shapes, cells) {
            let _ = sparrow::eval::nfp45::TAB.set(tab);
        }
    }

    // Launch `threads` independent parallel multi-start workers (zero synchronization!)
    let results: Vec<WorkerResult> = std::thread::scope(|s| {
        let task_ref = &task;
        let handles: Vec<_> = (0..threads)
            .map(|wid| {
                let wseed = seed.wrapping_mul(10007).wrapping_add(wid as u64 * 997 + 1);
                s.spawn(move || run_single_worker(task_ref, wid, wseed, time_sec))
            })
            .collect();
        handles.into_iter().filter_map(|h| h.join().ok().and_then(|r| r.ok())).collect()
    });

    let best = results.into_iter()
        .min_by(|a, b| a.length_mm.total_cmp(&b.length_mm))
        .unwrap_or_else(|| {
            let plan = task.variant_plan(0);
            let (pcs, set_ids, len) = task.exact_shelves(&plan);
            let viol = max_violation(&task.exact_shapes, &pcs, task.w_fabric, len, 0.0);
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
        mode: task.mode.as_str().into(),
        sparrow_len_mm: (best.sparrow_len_mm * 1000.0).round() / 1000.0,
        squeezed_mm: ((best.sparrow_len_mm - best.length_mm) * 1000.0).round() / 1000.0,
        max_viol_mm: (best.max_viol_mm * 100000.0).round() / 100000.0,
        sec: (t0.elapsed().as_secs_f64() * 1000.0).round() / 1000.0,
    };
    println!("{}", serde_json::to_string(&telem)?);
    Ok(())
}
