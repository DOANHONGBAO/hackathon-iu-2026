import re
V='vendor/sparrow/src/'
src=open('src/compact.rs',encoding='utf8').read()
a=src.index('/// Convex parts of a simple polygon'); b=src.index('/// Distance of two convex polygons')
cp=src[a:b].replace('fn convex_parts','pub fn convex_parts')
field='''//! Exhaustive placement search for items with a small discrete set of rotations: the loss of every pair (type, rotation) x (type, rotation)
//! is tabulated once on a grid of relative offsets (a rasterised no-fit polygon), so the weighted loss of ALL grid positions of an item in
//! the container is a sum of shifted tables. Replaces random sampling; the best cells are then refined with the exact evaluator.
use crate::consts::OVERLAP_PROXY_EPSILON_DIAM_RATIO;
use crate::quantify::tracker::CollisionTracker;
use jagua_rs::entities::{Item, Layout, PItemKey};
use jagua_rs::geometry::geo_enums::RotationRange;
use jagua_rs::geometry::{DTransformation, normalize_rotation};
use std::sync::{Arc, OnceLock};

type P2 = [f64; 2];
fn cross(o: P2, a: P2, b: P2) -> f64 { (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0]) }

'''+cp+'''
/// One item type in one rotation
struct Pose { rot: f32, parts: Vec<Vec<P2>>, poles: Vec<[f32; 3]>, bb: [f32; 4] }
struct Type { poses: Vec<Pose>, diam: f32, hull: f32 }
/// Loss at relative offsets ((x0 + ix) h, (y0 + iy) h) of the moving item, column by column
struct Table { x0: i32, y0: i32, nx: i32, ny: i32, v: Vec<f32> }

pub struct Field { h: f32, /** cells tried exactly per search */ pub k: usize, types: Vec<Type>, offs: Vec<usize>, np: usize, tabs: Vec<OnceLock<Table>> }

static FIELD: OnceLock<Field> = OnceLock::new();
pub fn active(item: &Item) -> Option<&'static Field> {
    FIELD.get().filter(|_| matches!(item.allowed_orientations().rotations(), RotationRange::Discrete(_)))
}

/// Convex hull, counter-clockwise
fn hull(mut p: Vec<P2>) -> Vec<P2> {
    p.sort_by(|a, b| a[0].total_cmp(&b[0]).then(a[1].total_cmp(&b[1])));
    let mut out: Vec<P2> = vec![];
    for pass in 0..2 {
        let base = out.len();
        let it: Box<dyn Iterator<Item = &P2>> = if pass == 0 { Box::new(p.iter()) } else { Box::new(p.iter().rev()) };
        for &q in it { while out.len() >= base + 2 && cross(out[out.len() - 2], out[out.len() - 1], q) <= 0.0 { out.pop(); } out.push(q); }
        out.pop();
    }
    out
}

impl Field {
    pub fn install(items: &[Arc<Item>], h: f32, k: usize) {
        let types: Vec<Type> = items.iter().map(|it| {
            let s = it.shape_cd();
            let v: Vec<P2> = s.vertices().iter().map(|p| [p.0 as f64, p.1 as f64]).collect();
            let parts = convex_parts(&v);
            let rots = match it.allowed_orientations().rotations() { RotationRange::Discrete(r) => r.clone(), _ => vec![0.0] };
            let poses = rots.into_iter().map(|rot| {
                let (sn, cs) = (rot as f64).sin_cos();
                let f = |p: &P2| [p[0] * cs - p[1] * sn, p[0] * sn + p[1] * cs];
                let bb = v.iter().map(f).fold([f32::MAX, f32::MAX, f32::MIN, f32::MIN], |b, p| [b[0].min(p[0] as f32), b[1].min(p[1] as f32), b[2].max(p[0] as f32), b[3].max(p[1] as f32)]);
                Pose { rot, bb, parts: parts.iter().map(|q| q.iter().map(f).collect()).collect(), poles: s.surrogate().poles.iter().map(|c| { let q = f(&[c.center.0 as f64, c.center.1 as f64]); [q[0] as f32, q[1] as f32, c.radius] }).collect() }
            }).collect();
            Type { poses, diam: s.diameter(), hull: s.surrogate().convex_hull_area }
        }).collect();
        let mut offs = vec![]; let mut np = 0;
        for t in &types { offs.push(np); np += t.poses.len(); }
        let tabs = (0..np * np).map(|_| OnceLock::new()).collect();
        let _ = FIELD.set(Field { h, k, types, offs, np, tabs });
    }

    fn pose_of(&self, i: usize, rot: f32) -> usize {
        let p = &self.types[i].poses;
        (0..p.len()).min_by(|&a, &b| normalize_rotation(rot - p[a].rot).abs().total_cmp(&normalize_rotation(rot - p[b].rot).abs())).unwrap()
    }

    fn table(&self, a: (usize, usize), b: (usize, usize)) -> &Table {
        self.tabs[(self.offs[a.0] + a.1) * self.np + self.offs[b.0] + b.1].get_or_init(|| self.build(a, b))
    }

    /// Loss of item a (moving) against item b (at the origin)
    fn build(&self, a: (usize, usize), b: (usize, usize)) -> Table {
        let h = self.h;
        let (ta, tb) = (&self.types[a.0], &self.types[b.0]);
        let (pa, pb) = (&ta.poses[a.1], &tb.poses[b.1]);
        let lo = |i: usize| ((pb.bb[i] - pa.bb[i + 2]) / h).floor() as i32;
        let hi = |i: usize| ((pb.bb[i + 2] - pa.bb[i]) / h).ceil() as i32;
        let (x0, y0) = (lo(0), lo(1));
        let (nx, ny) = (hi(0) - x0 + 1, hi(1) - y0 + 1);
        let mut inside = vec![false; (nx * ny) as usize];
        for p in &pa.parts { for q in &pb.parts {
            let m = hull(q.iter().flat_map(|u| p.iter().map(move |w| [u[0] - w[0], u[1] - w[1]])).collect());
            let (l, r) = m.iter().fold((f64::MAX, f64::MIN), |(l, r), v| (l.min(v[0]), r.max(v[0])));
            for ix in ((l / h as f64).ceil() as i32 - x0).max(0)..=((r / h as f64).floor() as i32 - x0).min(nx - 1) {
                let x = (x0 + ix) as f64 * h as f64;
                let (mut d, mut u) = (f64::MAX, f64::MIN);
                for i in 0..m.len() {
                    let (s, t) = (m[i], m[(i + 1) % m.len()]);
                    if (s[0] - x) * (t[0] - x) > 0.0 { continue; }
                    let y = if (t[0] - s[0]).abs() < 1e-9 { s[1] } else { s[1] + (t[1] - s[1]) * (x - s[0]) / (t[0] - s[0]) };
                    d = d.min(y); u = u.max(y);
                    if (t[0] - s[0]).abs() < 1e-9 { d = d.min(t[1]); u = u.max(t[1]); }
                }
                for iy in (((d / h as f64).ceil() as i32) - y0).max(0)..=((u / h as f64).floor() as i32 - y0).min(ny - 1) { inside[(ix * ny + iy) as usize] = true; }
            }
        } }
        let eps = ta.diam.max(tb.diam) * OVERLAP_PROXY_EPSILON_DIAM_RATIO;
        let pen = (ta.hull.sqrt() * tb.hull.sqrt()).sqrt();
        let v = inside.iter().enumerate().map(|(c, &on)| {
            if !on { return 0.0; }
            let (dx, dy) = ((x0 + c as i32 / ny) as f32 * h, (y0 + c as i32 % ny) as f32 * h);
            let mut o = 0.0f32;
            for p in &pa.poles { for q in &pb.poles {
                let pd = p[2] + q[2] - ((p[0] + dx - q[0]).powi(2) + (p[1] + dy - q[1]).powi(2)).sqrt();
                let e = if pd >= eps { pd } else { eps * eps / (2.0 * eps - pd) };
                o += e * p[2].min(q[2]);
            } }
            (o * std::f32::consts::PI + eps * eps).sqrt() * pen
        }).collect();
        Table { x0, y0, nx, ny, v }
    }

    /// The `n` best grid positions (local minima of the weighted loss) of item `pk` over the whole container and all rotations, best first
    pub fn best(&self, l: &Layout, pk: PItemKey, ct: &CollisionTracker, buf: &mut Vec<f32>) -> Vec<(f32, DTransformation)> {
        let h = self.h;
        let me = l.placed_items()[pk].item().idx();
        let c = l.container().outer_cd().bbox();
        let mut cand: Vec<(f32, DTransformation)> = vec![];
        let others: Vec<(usize, usize, f32, f32, f32)> = l.placed_items().iter().filter(|(k, _)| *k != pk).map(|(k, o)| {
            let dt = o.d_transf(); let i = o.item().idx();
            (i, self.pose_of(i, dt.rotation()), dt.translation().0, dt.translation().1, ct.get_pair_weight(pk, k))
        }).collect();
        for (r, p) in self.types[me].poses.iter().enumerate() {
            let (xl, xh) = match ct.period { Some(q) => { if p.bb[2] - p.bb[0] > q.w { continue; } (q.m, q.m + q.w) } None => (c.x_min - p.bb[0] + 0.01, c.x_max - p.bb[2] - 0.01) };
            let (yl, yh) = (c.y_min - p.bb[1] + 0.01, c.y_max - p.bb[3] - 0.01);
            if xh < xl || yh < yl { continue; }
            let (nx, ny) = (((xh - xl) / h).ceil() as i32 + ct.period.is_none() as i32, ((yh - yl) / h).ceil() as i32 + 1);
            buf.clear(); buf.resize((nx * ny) as usize, 0.0);
            for &(i, ro, ox, oy, w) in &others {
                let t = self.table((me, r), (i, ro));
                let cy = ((yl - oy) / h).round() as i32 - t.y0; // table row of cell row 0
                let (j0, j1) = ((-cy).max(0), (t.ny - cy).min(ny));
                if j0 >= j1 { continue; }
                let mut put = |ox: f32| {
                    let cx = ((xl - ox) / h).round() as i32 - t.x0;
                    for ix in (-cx).max(0)..(t.nx - cx).min(nx) {
                        let d = &mut buf[(ix * ny + j0) as usize..(ix * ny + j1) as usize];
                        let s = &t.v[((ix + cx) * t.ny + j0 + cy) as usize..((ix + cx) * t.ny + j1 + cy) as usize];
                        for (d, s) in d.iter_mut().zip(s) { *d += w * *s; }
                    }
                };
                put(ox);
                if let Some(q) = ct.period { for dx in q.offsets() { put(ox + dx); } }
            }
            let at = |i: i32, j: i32| buf[(i * ny + j) as usize];
            for i in 0..nx { for j in 0..ny {
                let v = at(i, j);
                if cand.len() >= 4 * self.k && v >= cand[4 * self.k - 1].0 { continue; }
                let low = (j == 0 || v <= at(i, j - 1)) && (j + 1 == ny || v < at(i, j + 1) || (v == 0.0 && (i + j) % 7 == 0)) && (i == 0 || v <= at(i - 1, j)) && (i + 1 == nx || v <= at(i + 1, j));
                if !low { continue; }
                let dt = DTransformation::new(p.rot, ((xl + i as f32 * h).min(xh), (yl + j as f32 * h).min(yh)));
                let pos = cand.partition_point(|x| x.0 <= v);
                cand.insert(pos, (v, dt));
                cand.truncate(4 * self.k);
            } }
        }
        cand
    }
    pub fn step(&self) -> f32 { self.h }
}
'''
open(V+'sample/field.rs','w',encoding='utf8').write(field)
p=V+'sample/mod.rs'; s=open(p).read(); open(p,'w').write(s.rstrip()+'\npub mod field;\n')
p=V+'sample/search.rs'; s=open(p,encoding='utf8').read()
s+='''
/// Counterpart of `search_placement` for discrete rotations: candidates come from the exhaustive grid search of `field`
pub fn search_placement_field(f: &super::field::Field, l: &Layout, item: &Item, pk: PItemKey, ct: &crate::quantify::tracker::CollisionTracker, mut evaluator: impl SampleEvaluator, keep: bool, sample_config: SampleConfig, rng: &mut impl Rng) -> (Option<(DTransformation, SampleEval)>, usize) {
    thread_local! { static BUF: std::cell::RefCell<Vec<f32>> = const { std::cell::RefCell::new(vec![]) }; }
    let item_min_dim = f32::min(item.shape_cd().bbox().width(), item.shape_cd().bbox().height());
    let mut best_samples = BestSamples::new(sample_config.n_coord_descents, item_min_dim * UNIQUE_SAMPLE_THRESHOLD);
    if keep {
        let dt = l.placed_items()[pk].d_transf();
        let eval = evaluator.evaluate_sample(dt, None);
        best_samples.report(dt, eval);
    }
    let cand = BUF.with_borrow_mut(|b| f.best(l, pk, ct, b));
    let mut used: Vec<DTransformation> = vec![];
    for (_, dt) in cand {
        if used.len() >= f.k { break; }
        if used.iter().any(|o| super::best_samples::dtransfs_are_similar(*o, dt, 3.0 * f.step(), 3.0 * f.step())) { continue; }
        used.push(dt);
        let eval = evaluator.evaluate_sample(dt, Some(best_samples.upper_bound()));
        best_samples.report(dt, eval);
        if matches!(eval, SampleEval::Clear { .. }) { break; }
    }
    let mut pre = prerefine_cd_config(item);
    pre.t_step_init = pre.t_step_init.min(f.step());
    pre.t_step_limit = pre.t_step_limit.min(f.step() * 0.3);
    for start in best_samples.samples.clone() {
        if matches!(start.1, SampleEval::Clear { .. } | SampleEval::Invalid) { continue; }
        let descended = refine_coord_desc(start, &mut evaluator, pre, rng);
        best_samples.report(descended.0, descended.1);
    }
    let final_sample = best_samples.best().map(|s| if matches!(s.1, SampleEval::Clear { .. }) { s } else { refine_coord_desc(s, &mut evaluator, final_refine_cd_config(item), rng) });
    (final_sample, evaluator.n_evals())
}
'''
open(p,'w',encoding='utf8').write(s)
p=V+'optimizer/worker.rs'; s=open(p,encoding='utf8').read()
s=s.replace('''                let (best_sample, n_evals) =
                    search::search_placement(''','''                let (best_sample, n_evals) = if let Some(f) = crate::sample::field::active(item) {
                    search::search_placement_field(f, self.prob.layout(), item, pk, &self.ct, evaluator, true, self.sample_config, &mut self.rng)
                } else {
                    search::search_placement(''',1).replace("Some(pk), evaluator, self.sample_config, &mut self.rng);","Some(pk), evaluator, self.sample_config, &mut self.rng) };",1)
open(p,'w',encoding='utf8').write(s)
p='src/global.rs'; s=open(p,encoding='utf8').read()
n=s.count('search_placement(sep.prob.layout(), &item, Some(')
s=re.sub(r'search_placement\(sep\.prob\.layout\(\), &item, Some\((\w+)\), ev, sc, &mut r\)',r'match sparrow::sample::field::active(&item) { Some(f) => search_placement_field(f, sep.prob.layout(), &item, \1, &sep.ct, ev, false, sc, &mut r), None => search_placement(sep.prob.layout(), &item, Some(\1), ev, sc, &mut r) }',s)
s=s.replace('use sparrow::sample::search::search_placement;','use sparrow::sample::search::{search_placement, search_placement_field};')
print(n,s.count('search_placement_field(f'))
open(p,'w',encoding='utf8').write(s)
p='src/main.rs'; s=open(p,encoding='utf8').read()
s=s.replace('''    let time: f32 = get("--time"''','''    // --field H,K: exhaustive placement search on an H mm grid, best K cells refined (only where rotations are discrete)
    let fl = get("--field", "");
    if !fl.is_empty() { if let Some(i) = coarse.as_ref().or((!inst.rots.is_empty()).then_some(&inst)) { let v: Vec<f32> = fl.split(',').map(|x| x.parse().unwrap()).collect(); sparrow::sample::field::Field::install(&i.items, v[0], v[1] as usize); } }
    let time: f32 = get("--time"''',1)
s=s.replace('''if std::env::args().any(|a| a == "--compact") { compact::compact(&inst, &b, end + Duration::from_secs(20)) } else { b };''','''if std::env::args().any(|a| a == "--compact") { if std::env::args().any(|a| a == "--fastlp") && !inst.rots.is_empty() { compact::compact_t(&inst, &b, end + Duration::from_secs(20)) } else { compact::compact(&inst, &b, end + Duration::from_secs(20)) } } else { b };''',1)
s=s.replace('''        Ok(compact::compact(inst, &b, dl))''','''        if has("--fastlp") && !inst.rots.is_empty() { return Ok(compact::compact_t(inst, &b, dl)); }
        Ok(compact::compact(inst, &b, dl))''',1)
open(p,'w',encoding='utf8').write(s)
