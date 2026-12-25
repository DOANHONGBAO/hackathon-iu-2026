//! Instance loading, f64 export and exact f64 verification.
use anyhow::Result;
use jagua_rs::entities::Item;
use jagua_rs::geometry::DTransformation;
use jagua_rs::io::import::Importer;
use jagua_rs::probs::spp::entities::{SPInstance, Strip};
use jagua_rs::probs::spp::io::ext_repr::ExtSPInstance;
use serde::Deserialize;
use sparrow::config::DEFAULT_SPARROW_CONFIG;
use std::sync::Arc;

pub const SEP: f32 = 1.005; // knife gap 1 mm + margin for f32 rounding
pub fn arg(k: &str) -> Option<String> { let mut a = std::env::args().skip_while(|x| x != k); a.next(); a.next() }

pub const PAD: f64 = 0.01; // keep this far from the fabric edge, then shift back

#[derive(Deserialize)]
struct RawPiece { id: String, quantity: usize, vertices: Option<Vec<[f64; 2]>>, radius: Option<f64> }
#[derive(Deserialize)]
struct Raw { #[serde(rename = "L")] l: f64, #[serde(rename = "W")] w: f64, pieces: Vec<RawPiece>, #[serde(default)] rotations: Vec<f64> }

/// All nonnegative integer multiples of 45 degrees modulo one full turn.
/// A file can further restrict the grid, but an empty intersection must never
/// reach the importer (where an empty list means continuous rotation).
fn grid_angles(file: &[f64]) -> Result<Vec<f64>> {
    let angles: Vec<_> = (0..8).map(|k| (45 * k) as f64)
        .filter(|a| file.is_empty() || file.iter().any(|b| (a - b).rem_euclid(360.0) == 0.0))
        .collect();
    anyhow::ensure!(!angles.is_empty(), "no allowed rotation is a multiple of 45 degrees");
    Ok(angles)
}

pub struct Piece { pub id: String, pub qty: usize, pub verts: Vec<[f64; 2]>, pub radius: Option<f64> }

pub struct Inst {
    pub l: f64, pub w: f64, pub pieces: Vec<Piece>, pub set_area: f64, pub dmax: f32, /** smallest usable period */ pub min_w: f32,
    /** no more sets than this (room in the strip rows) */ pub cap: usize, /** strips laid in rows beside this narrower fabric */ pub rows: Option<Arc<Rows>>,
    pub items: Vec<Arc<Item>>, base: Strip, /** allowed rotations, degrees; empty = free */ pub rots: Vec<f32>,
}

/// (piece type, pose) with the pose relative to the centred shape
pub type Pl = (usize, DTransformation);

/// (piece type, vertices, centre) on the fabric
pub type Shape = (usize, Vec<[f64; 2]>, [f64; 2]);

/// Long straight pieces laid end to end in full rows along the upper fabric edge, outside the repeating pattern
pub struct Rows { pub full: Inst, /** piece types laid in rows */ pub ids: Vec<usize>, /** types of the narrower fabric -> types of the file */ pub map: Vec<usize>, /** width left for the other pieces */ pub w: f64, pub cap: usize, pub fixed: Vec<Shape>, /** expected extra sets */ pub gain: f64 }

/// Piece turned so that its smallest bounding rectangle lies along x with a corner at the origin: (vertices, length, height)
fn flat(v: &[[f64; 2]]) -> (Vec<[f64; 2]>, f64, f64) {
    let mut best = (f64::MAX, vec![], 0.0, 0.0);
    for i in 0..v.len() {
        let (a, b) = (v[i], v[(i + 1) % v.len()]); let d = (b[0] - a[0]).hypot(b[1] - a[1]);
        if d < 1e-9 { continue; }
        let (c, s) = ((b[0] - a[0]) / d, (b[1] - a[1]) / d);
        for (c, s) in [(c, -s), (-s, -c)] { // the edge along x, or along y
            let p: Vec<[f64; 2]> = v.iter().map(|q| [c * q[0] - s * q[1], s * q[0] + c * q[1]]).collect();
            let b = p.iter().fold([f64::MAX, f64::MAX, f64::MIN, f64::MIN], |b, q| [b[0].min(q[0]), b[1].min(q[1]), b[2].max(q[0]), b[3].max(q[1])]);
            let (l, h) = (b[2] - b[0], b[3] - b[1]);
            if l >= h && l * h < best.0 { best = (l * h, p.iter().map(|q| [q[0] - b[0], q[1] - b[1]]).collect(), l, h); }
        }
    }
    (best.1, best.2, best.3)
}

impl Rows {
    /// Best choice of strip types and rows for this file, if it promises more sets (free rotation only).
    /// `loss`: density the other pieces lose without the strips
    pub fn plan(path: &str, loss: f64) -> Result<Option<Rows>> {
        const G: f64 = 1.01;
        let full = Inst::load(path)?;
        if !full.rots.is_empty() { return Ok(None); }
        let (l, w) = (full.l - 0.01, full.w - 0.005);
        let mut st: Vec<(usize, Vec<[f64; 2]>, f64, f64, f64)> = full.pieces.iter().enumerate().filter(|(_, p)| p.radius.is_none() && p.qty > 0).filter_map(|(i, p)| {
            let (v, a, h) = flat(&p.verts); let ar = area(&p.verts);
            (a > 100.0 && a < l && ar / (a * h) > 0.93).then_some((i, v, a, h, ar * p.qty as f64))
        }).collect();
        st.sort_by(|a, b| b.4.total_cmp(&a.4)); st.truncate(6);
        // densities the pattern may reach, all equally likely
        let rho: Vec<f64> = (0..=16).map(|i| 0.865 + 0.0025 * i as f64).collect();
        let mean = |f: &dyn Fn(f64) -> f64| rho.iter().map(|r| f(*r)).sum::<f64>() / rho.len() as f64;
        let usual = mean(&|r| (r * full.l * full.w / full.set_area).floor());
        let top = (full.l * full.w / full.set_area) as usize;
        let mut best: Option<(f64, usize, Vec<usize>, f64, Vec<Shape>)> = None; // gain, sets, types, free width, strips
        for m in 1usize..1 << st.len() {
            let s: Vec<_> = st.iter().enumerate().filter(|(j, _)| m >> j & 1 == 1).map(|x| x.1).collect();
            if s.len() == full.pieces.len() { continue; }
            let rest = full.set_area - s.iter().map(|t| t.4).sum::<f64>();
            for n in ((top as f64 * 0.8) as usize).max(1)..=top { // rows with exactly the strips of n sets, first fit, high strips first
                let mut it: Vec<_> = s.iter().flat_map(|t| std::iter::repeat_n(*t, full.pieces[t.0].qty * n)).collect();
                it.sort_by(|a, b| b.3.total_cmp(&a.3).then(b.2.total_cmp(&a.2)));
                let mut rows: Vec<(f64, f64, Vec<(usize, &Vec<[f64; 2]>, f64)>)> = vec![]; // (used length, height, strips and their x)
                for t in it {
                    match rows.iter_mut().find(|r| r.0 + t.2 <= l) { Some(r) => { r.2.push((t.0, &t.1, r.0)); r.0 += t.2 + G; } None => rows.push((0.005 + t.2 + G, t.3, vec![(t.0, &t.1, 0.005)])) }
                }
                let free = full.w - rows.iter().map(|r| r.1 + G).sum::<f64>();
                if free < full.w * 0.4 { break; }
                let gain = mean(&|r| ((r - loss) * full.l * free / rest).floor().min(n as f64)) - usual;
                if best.as_ref().is_some_and(|b| gain <= b.0 + 1e-9) { continue; }
                let (mut y, mut fixed) = (w, vec![]);
                for r in &rows { y -= r.1; for (i, v, x) in &r.2 { fixed.push((*i, v.iter().map(|p| [p[0] + x, p[1] + y]).collect(), [0.0, 0.0])); } y -= G; }
                let ids: Vec<usize> = s.iter().map(|t| t.0).collect();
                best = Some((gain, n, ids, free, fixed));
            }
        }
        Ok(best.map(|(gain, cap, ids, w, fixed)| Rows { map: (0..full.pieces.len()).filter(|i| !ids.contains(i)).collect(), ids, w, cap, fixed, gain, full }))
    }
}

impl Inst {
    /// Build a per-piece 4-angle coarse search instance for `--rot45 --opt`:
    /// each piece gets its tightest 4-angle family (`{45,135,225,315}` when its 45-deg
    /// bounding box is at least 3% smaller than its 0-deg box, else `{0,90,180,270}`).
    /// Both families preserve 180-deg half-turn symmetry and are strict subsets of `base.rots`.
    pub fn load_smart_coarse(path: &str, base: &Inst, rows: Option<Arc<Rows>>) -> Result<Option<Inst>> {
        let has = |deg: f32| base.rots.iter().any(|&r| (r - deg).rem_euclid(360.0).min(360.0 - (r - deg).rem_euclid(360.0)) < 1e-3);
        let axial = [0.0f64, 90.0, 180.0, 270.0];
        let diag = [45.0f64, 135.0, 225.0, 315.0];
        if base.rots.len() < 8
            || !axial.iter().all(|&a| has(a as f32))
            || !diag.iter().all(|&a| has(a as f32))
        {
            return Ok(None);
        }
        let mut raw: Raw = serde_json::from_str(&std::fs::read_to_string(path)?)?;
        if let Some(r) = &rows { raw.w = r.w; let mut i = 0; raw.pieces.retain(|_| { i += 1; !r.ids.contains(&(i - 1)) }); }
        let mut pieces = vec![];
        let mut set_area = 0.0;
        let mut item_rots: Vec<[f64; 4]> = Vec::with_capacity(raw.pieces.len());
        let bb_area = |verts: &[[f64; 2]], deg: f64| -> f64 {
            let (s, c) = deg.to_radians().sin_cos();
            let b = verts.iter().fold([f64::MAX, f64::MAX, f64::MIN, f64::MIN], |b, v| {
                let (x, y) = (c * v[0] - s * v[1], s * v[0] + c * v[1]);
                [b[0].min(x), b[1].min(y), b[2].max(x), b[3].max(y)]
            });
            (b[2] - b[0]) * (b[3] - b[1])
        };
        for p in raw.pieces {
            let verts = match (&p.vertices, p.radius) {
                (Some(v), _) => { set_area += area(v) * p.quantity as f64; v.clone() }
                (None, Some(r)) => {
                    set_area += std::f64::consts::PI * r * r * p.quantity as f64;
                    let n = 64; let rr = r / (std::f64::consts::PI / n as f64).cos();
                    (0..n).map(|i| { let a = 2.0 * std::f64::consts::PI * i as f64 / n as f64; [rr * a.cos(), rr * a.sin()] }).collect()
                }
                _ => anyhow::bail!("piece without geometry"),
            };
            let fam = if p.radius.is_none() && bb_area(&verts, 45.0) < bb_area(&verts, 0.0) * 0.97 {
                diag
            } else {
                axial
            };
            item_rots.push(fam);
            pieces.push(Piece { id: p.id, qty: p.quantity, verts, radius: p.radius });
        }
        let ext = serde_json::json!({"name": "x", "min_item_separation": SEP, "strip_height": raw.w - 2.0 * PAD,
            "items": pieces.iter().enumerate().map(|(i, p)| serde_json::json!({"id": i, "demand": p.qty.max(1),
                "orientation": {"rotation": {"mode": "discrete", "angles": item_rots[i]}},
                "shape": {"type": "simple_polygon", "data": p.verts}})).collect::<Vec<_>>()});
        let ext: ExtSPInstance = serde_json::from_value(ext)?;
        let mut c = DEFAULT_SPARROW_CONFIG;
        if let Some(p) = arg("--poles").or(std::env::args().any(|a| a == "--fast").then(|| "20,10,8".into())) {
            let p: Vec<usize> = p.split(',').map(|x| x.parse().unwrap()).collect();
            c.cde_config.item_surrogate_config.n_pole_limits = [(p[0], 0.0), (p[1], 0.8), (p[2], 0.9)];
        }
        let imp = Importer::new(c.cde_config, c.poly_simpl_tolerance, c.narrow_concavity_cutoff_ratio);
        let sp = jagua_rs::probs::spp::io::import_instance(&imp, &ext)?;
        let items: Vec<_> = sp.items.iter().map(|(i, _)| i.clone()).collect();
        let dmax = items.iter().map(|i| i.shape_cd().diameter()).fold(0.0, f32::max);
        let min_w = items.iter().enumerate().map(|(idx, it)| item_rots[idx].iter().map(|&a| {
            let (s, c) = (a as f32).to_radians().sin_cos();
            let (lo, hi) = it.shape_cd().vertices().iter().map(|p| p.0 * c - p.1 * s).fold((f32::MAX, f32::MIN), |(l, h), x| (l.min(x), h.max(x)));
            hi - lo
        }).fold(f32::MAX, f32::min)).fold(0.0, f32::max) * 1.1 + 2.0;
        Ok(Some(Inst { cap: rows.as_ref().map_or(usize::MAX, |r| r.cap), rows, rots: base.rots.clone(), min_w, l: raw.l, w: raw.w, pieces, set_area, dmax, items, base: sp.base_strip }))
    }

    pub fn load(path: &str) -> Result<Inst> { Self::load_rot(path, None) }
    /// True when turning any allowed pose by 180 degrees is allowed too
    pub fn half_turn(&self) -> bool { self.rots.iter().all(|a| self.rots.iter().any(|b| { let e = (a + 180.0 - b).rem_euclid(360.0); e.min(360.0 - e) < 1e-3 })) }
    /// `rots`: overrides the allowed rotations of the file
    pub fn load_rot(path: &str, rots: Option<Vec<f64>>) -> Result<Inst> { Self::load_part(path, rots, None) }
    /// `rows`: only the pieces that are not laid in rows, on the fabric left beside the rows
    pub fn load_part(path: &str, rots: Option<Vec<f64>>, rows: Option<Arc<Rows>>) -> Result<Inst> {
        let mut raw: Raw = serde_json::from_str(&std::fs::read_to_string(path)?)?;
        if let Some(r) = &rows { raw.w = r.w; let mut i = 0; raw.pieces.retain(|_| { i += 1; !r.ids.contains(&(i - 1)) }); }
        if let Some(r) = rots {
            raw.rotations = r;
        } else if std::env::args().any(|a| a == "--rot45") {
            raw.rotations = grid_angles(&raw.rotations)?;
        }
        let mut pieces = vec![];
        let mut set_area = 0.0;
        for p in raw.pieces {
            let verts = match (&p.vertices, p.radius) {
                (Some(v), _) => { set_area += area(v) * p.quantity as f64; v.clone() }
                (None, Some(r)) => {
                    set_area += std::f64::consts::PI * r * r * p.quantity as f64;
                    let n = 64; let rr = r / (std::f64::consts::PI / n as f64).cos();
                    (0..n).map(|i| { let a = 2.0 * std::f64::consts::PI * i as f64 / n as f64; [rr * a.cos(), rr * a.sin()] }).collect()
                }
                _ => anyhow::bail!("piece without geometry"),
            };
            pieces.push(Piece { id: p.id, qty: p.quantity, verts, radius: p.radius });
        }
        // allowed rotations in degrees; empty = free rotation
        let rot = if raw.rotations.is_empty() { serde_json::json!({"mode": "continuous"}) } else { serde_json::json!({"mode": "discrete", "angles": raw.rotations}) };
        let angs: Vec<f32> = if raw.rotations.is_empty() { (0..90).map(|a| a as f32 * 2.0).collect() } else { raw.rotations.iter().map(|a| *a as f32).collect() };
        let ext = serde_json::json!({"name": "x", "min_item_separation": SEP, "strip_height": raw.w - 2.0 * PAD,
            "items": pieces.iter().enumerate().map(|(i, p)| serde_json::json!({"id": i, "demand": p.qty.max(1),
                "orientation": {"rotation": rot},
                "shape": {"type": "simple_polygon", "data": p.verts}})).collect::<Vec<_>>()});
        let ext: ExtSPInstance = serde_json::from_value(ext)?;
        let mut c = DEFAULT_SPARROW_CONFIG;
        // --poles a,b,c: at most a circles per piece in the overlap measure, b from 80 % coverage on, c from 90 % (--fast: 20,10,8)
        if let Some(p) = arg("--poles").or(std::env::args().any(|a| a == "--fast").then(|| "20,10,8".into())) { let p: Vec<usize> = p.split(',').map(|x| x.parse().unwrap()).collect(); c.cde_config.item_surrogate_config.n_pole_limits = [(p[0], 0.0), (p[1], 0.8), (p[2], 0.9)]; }
        let imp = Importer::new(c.cde_config, c.poly_simpl_tolerance, c.narrow_concavity_cutoff_ratio);
        let sp = jagua_rs::probs::spp::io::import_instance(&imp, &ext)?;
        let items: Vec<_> = sp.items.iter().map(|(i, _)| i.clone()).collect();
        let dmax = items.iter().map(|i| i.shape_cd().diameter()).fold(0.0, f32::max);
        // every piece must fit on the cylinder in some rotation, with room to spare
        let min_w = items.iter().map(|i| angs.iter().map(|a| {
            let (s, c) = a.to_radians().sin_cos();
            let (lo, hi) = i.shape_cd().vertices().iter().map(|p| p.0 * c - p.1 * s).fold((f32::MAX, f32::MIN), |(l, h), x| (l.min(x), h.max(x)));
            hi - lo
        }).fold(f32::MAX, f32::min)).fold(0.0, f32::max) * 1.1 + 2.0;
        let rots = if raw.rotations.is_empty() { vec![] } else { angs.clone() };
        Ok(Inst { cap: rows.as_ref().map_or(usize::MAX, |r| r.cap), rows, rots, min_w, l: raw.l, w: raw.w, pieces, set_area, dmax, items, base: sp.base_strip })
    }

    pub fn inner_l(&self) -> f32 { (self.l - 2.0 * PAD) as f32 }

    pub fn sp(&self, sets: usize, width: f32) -> SPInstance {
        let mut s = self.base; s.set_width(width);
        SPInstance::new(self.items.iter().zip(&self.pieces).map(|(i, p)| (i.clone(), p.qty * sets)).collect(), s)
    }

    /// Closest legal orientation, using circular distance. Recompute in f64
    /// before verifying positions so repeated half turns cannot drift off-grid.
    pub fn angle(&self, radians: f32) -> f64 {
        if self.rots.is_empty() { return radians as f64; }
        let degrees = (radians as f64).to_degrees();
        let distance = |a: f32| ((degrees - a as f64 + 180.0).rem_euclid(360.0) - 180.0).abs();
        let a = self.rots.iter().copied().min_by(|a, b| distance(*a).total_cmp(&distance(*b))).unwrap();
        (a as f64).to_radians()
    }

    /// Exact f64 positions of the original polygon for a pose
    pub fn place(&self, (idx, dt): &Pl) -> (Vec<[f64; 2]>, [f64; 2]) {
        let pre = self.items[*idx].shape_orig().pre_transform.translation();
        let (s, c) = self.angle(dt.rotation()).sin_cos();
        let (tx, ty) = dt.translation();
        let f = |x: f64, y: f64| {
            let (x, y) = (x + pre.0 as f64, y + pre.1 as f64);
            [c * x - s * y + tx as f64 + PAD, s * x + c * y + ty as f64 + PAD]
        };
        (self.pieces[*idx].verts.iter().map(|v| f(v[0], v[1])).collect(), f(0.0, 0.0))
    }

    /// Exact f64 shapes of a layout
    pub fn shapes(&self, pls: &[Pl]) -> Vec<Shape> { pls.iter().map(|p| { let (v, c) = self.place(p); (p.0, v, c) }).collect() }

    /// Safety net: shelves of axis-aligned bounding boxes, placed directly in f64. Always valid, never clever.
    pub fn shelves(&self) -> Vec<Shape> {
        let g = 1.0 + 1e-4;
        // (vertices, centre, width, height) with the box at the origin
        let pose = |p: &Piece, degrees: f32| {
            let (s, c) = match degrees {
                0.0 => (0.0, 1.0), 90.0 => (1.0, 0.0),
                180.0 => (0.0, -1.0), 270.0 => (-1.0, 0.0),
                _ => (degrees as f64).to_radians().sin_cos(),
            };
            let f = |v: [f64; 2]| [c * v[0] - s * v[1], s * v[0] + c * v[1]];
            let mut vs: Vec<[f64; 2]> = p.verts.iter().map(|v| f(*v)).collect();
            let (x0, y0, x1, y1) = match p.radius { Some(r) => (-r, -r, r, r), None => vs.iter().fold((f64::MAX, f64::MAX, f64::MIN, f64::MIN), |b, v| (b.0.min(v[0]), b.1.min(v[1]), b.2.max(v[0]), b.3.max(v[1]))) };
            for v in vs.iter_mut() { *v = [v[0] - x0, v[1] - y0]; }
            (vs, [-x0, -y0], x1 - x0, y1 - y0)
        };
        let mut best: (usize, Vec<Shape>) = (0, vec![]);
        let mut angles = if self.rots.is_empty() { vec![0.0, 90.0] } else { self.rots.clone() };
        angles.sort_by_key(|a| a % 90.0 != 0.0); // prefer axial poses on ties
        let choices: Vec<_> = self.pieces.iter().map(|p| {
            angles.iter().map(|&a| pose(p, a))
                .filter(|q| q.2 <= self.l && q.3 <= self.w).collect::<Vec<_>>()
        }).collect();
        if choices.iter().any(Vec::is_empty) { return vec![]; }
        // Keep the original upright and horizontal starts. Also try the
        // tightest bounding box and the least width per copy in a full column.
        for strategy in 0..4 {
            let ps: Vec<_> = choices.iter().map(|poses| {
                let cost = |w: f64, h: f64| match strategy {
                    0 => if h >= w { 0.0 } else { 1.0 },
                    1 => if w >= h { 0.0 } else { 1.0 },
                    2 => w * h,
                    _ => (w + g) / ((self.w + g) / (h + g)).floor(),
                };
                poses.iter().min_by(|a, b| cost(a.2, a.3).total_cmp(&cost(b.2, b.3))).unwrap()
            }).collect();
            let mut ord: Vec<usize> = (0..ps.len()).collect();
            ord.sort_by(|a, b| ps[*b].2.total_cmp(&ps[*a].2));
            // columns of decreasing width, filled bottom-up
            let run = |n: usize, keep: bool| -> Option<Vec<Shape>> {
                let (mut x, mut cw, mut y, mut out) = (0.0, 0.0f64, 0.0, vec![]);
                for &i in &ord { for _ in 0..self.pieces[i].qty * n {
                    let p = ps[i];
                    if y + p.3 > self.w { x += cw + g; cw = 0.0; y = 0.0; }
                    if x + p.2 > self.l { return None; }
                    if keep { out.push((i, p.0.iter().map(|v| [v[0] + x, v[1] + y]).collect(), [p.1[0] + x, p.1[1] + y])); }
                    cw = cw.max(p.2); y += p.3 + g;
                } }
                Some(out)
            };
            let (mut lo, mut hi) = (0, ((self.l * self.w / self.set_area) as usize).min(200_000 / self.pieces.iter().map(|p| p.qty).sum::<usize>().max(1)) + 1);
            while hi - lo > 1 { let m = (lo + hi) / 2; if run(m, false).is_some() { lo = m } else { hi = m } }
            if lo > best.0 { best = (lo, run(lo, true).unwrap()); }
        }
        best.1
    }

    /// Number of sets that are valid in exact f64 geometry plus the output JSON. Offending pieces are dropped.
    pub fn export(&self, shapes: &[Shape]) -> (usize, String) {
        if let Some(r) = &self.rows { return r.full.export(&shapes.iter().map(|s| (r.map[s.0], s.1.clone(), s.2)).chain(r.fixed.iter().cloned()).collect::<Vec<_>>()); }
        let g = 1.0 + 1e-5;
        let bb: Vec<[f64; 4]> = shapes.iter().map(|(i, v, c)| match self.pieces[*i].radius {
            Some(r) => [c[0] - r, c[1] - r, c[0] + r, c[1] + r],
            None => v.iter().fold([f64::MAX, f64::MAX, f64::MIN, f64::MIN], |b, p| [b[0].min(p[0]), b[1].min(p[1]), b[2].max(p[0]), b[3].max(p[1])]),
        }).collect();
        let mut ok: Vec<bool> = bb.iter().map(|b| b[0] >= 0.0 && b[1] >= 0.0 && b[2] <= self.l && b[3] <= self.w).collect();
        let mut ord: Vec<usize> = (0..shapes.len()).collect();
        ord.sort_by(|a, b| bb[*a][0].total_cmp(&bb[*b][0]));
        for (a, &i) in ord.iter().enumerate() {
            for &j in &ord[a + 1..] {
                if bb[j][0] > bb[i][2] + g { break; }
                if !ok[i] { break; }
                if !ok[j] || bb[i][1] > bb[j][3] + g || bb[j][1] > bb[i][3] + g { continue; }
                let (p, q) = (&shapes[i], &shapes[j]);
                let d = match (self.pieces[p.0].radius, self.pieces[q.0].radius) {
                    (Some(r), Some(s)) => (p.2[0] - q.2[0]).hypot(p.2[1] - q.2[1]) - r - s,
                    _ => poly_dist(&p.1, &q.1), // circles are represented by a circumscribed polygon here: conservative
                };
                if d < g { ok[j] = false; }
            }
        }
        let mut by: Vec<Vec<usize>> = vec![vec![]; self.pieces.len()];
        for (i, p) in shapes.iter().enumerate() { if ok[i] { by[p.0].push(i); } }
        let n = by.iter().zip(&self.pieces).filter(|(_, p)| p.qty > 0).map(|(v, p)| v.len() / p.qty).min().unwrap_or(0);
        let mut out = vec![];
        for s in 0..n {
            for (t, p) in self.pieces.iter().enumerate() {
                for q in 0..p.qty {
                    let (_, v, c) = &shapes[by[t][s * p.qty + q]];
                    out.push(match p.radius {
                        Some(_) => serde_json::json!({"set_id": s + 1, "piece_id": p.id, "center": c}),
                        None => serde_json::json!({"set_id": s + 1, "piece_id": p.id, "vertices": v}),
                    });
                }
            }
        }
        (n, serde_json::json!({"placements": out}).to_string())
    }
}

pub fn area(v: &[[f64; 2]]) -> f64 {
    let n = v.len();
    (0..n).map(|i| { let (a, b) = (v[i], v[(i + 1) % n]); a[0] * b[1] - b[0] * a[1] }).sum::<f64>().abs() / 2.0
}

fn pt_seg(p: [f64; 2], a: [f64; 2], b: [f64; 2]) -> f64 {
    let (dx, dy) = (b[0] - a[0], b[1] - a[1]);
    let l2 = dx * dx + dy * dy;
    let t = if l2 == 0.0 { 0.0 } else { (((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / l2).clamp(0.0, 1.0) };
    (p[0] - a[0] - t * dx).hypot(p[1] - a[1] - t * dy)
}

fn inside(p: [f64; 2], v: &[[f64; 2]]) -> bool {
    let mut r = false;
    let mut j = v.len() - 1;
    for i in 0..v.len() {
        if (v[i][1] > p[1]) != (v[j][1] > p[1]) && p[0] < (v[j][0] - v[i][0]) * (p[1] - v[i][1]) / (v[j][1] - v[i][1]) + v[i][0] { r = !r; }
        j = i;
    }
    r
}

/// Minimum distance between two simple polygons (0 when they intersect or contain each other)
pub fn poly_dist(a: &[[f64; 2]], b: &[[f64; 2]]) -> f64 {
    if inside(a[0], b) || inside(b[0], a) { return 0.0; }
    let cr = |o: [f64; 2], p: [f64; 2], q: [f64; 2]| (p[0] - o[0]) * (q[1] - o[1]) - (p[1] - o[1]) * (q[0] - o[0]);
    let mut d = f64::MAX;
    for i in 0..a.len() {
        let (a1, a2) = (a[i], a[(i + 1) % a.len()]);
        for j in 0..b.len() {
            let (b1, b2) = (b[j], b[(j + 1) % b.len()]);
            if cr(a1, a2, b1) * cr(a1, a2, b2) < 0.0 && cr(b1, b2, a1) * cr(b1, b2, a2) < 0.0 { return 0.0; }
            d = d.min(pt_seg(a1, b1, b2)).min(pt_seg(b1, a1, a2));
        }
    }
    d
}

#[cfg(test)]
mod tests {
    use super::*;
    use sparrow::sample::uniform_sampler::convert_sample_to_closest_feasible;

    #[test]
    fn grid_intersects_file_limits() {
        assert_eq!(grid_angles(&[]).unwrap(), [0., 45., 90., 135., 180., 225., 270., 315.]);
        assert_eq!(grid_angles(&[405., 90., 20., 45., 720.]).unwrap(), [0., 45., 90.]);
        assert!(grid_angles(&[10., 20.]).is_err());
    }

    #[test]
    fn sampler_and_export_use_the_nearest_turn() {
        let inst = Inst::load_rot("../data/stress/example.json", Some(grid_angles(&[]).unwrap())).unwrap();
        let item = &inst.items[0];
        for k in 0..16 {
            for offset in [-21., 0., 21.] {
                let a = (45.0 * k as f32 + offset).to_radians();
                let dt = DTransformation::new(a, (150., 150.));
                let expected = (45.0 * (k % 8) as f64).to_radians();
                let snapped = convert_sample_to_closest_feasible(dt, item);
                assert!((snapped.rotation() as f64 - expected).abs() < 1e-6);
                let v = inst.place(&(0, dt)).0;
                assert!((v[1][0] - v[0][0] - 60. * expected.cos()).abs() < 1e-10);
                assert!((v[1][1] - v[0][1] - 60. * expected.sin()).abs() < 1e-10);
            }
        }
    }

    #[test]
    fn smart_coarse_picks_diagonal_family_for_slanted_pieces() {
        let base = Inst::load_rot("../data/stress/diagonal_only.json", Some(grid_angles(&[]).unwrap())).unwrap();
        let sc = Inst::load_smart_coarse("../data/stress/diagonal_only.json", &base, None).unwrap().unwrap();
        assert!(sc.half_turn());
        // diagonal_only.json has an axis-aligned 4000x300 strip (axial family).
        assert_eq!(sc.items.len(), base.items.len());
        let base2 = Inst::load_rot("../data/stress/example.json", Some(grid_angles(&[]).unwrap())).unwrap();
        let sc2 = Inst::load_smart_coarse("../data/stress/example.json", &base2, None).unwrap().unwrap();
        assert!(sc2.half_turn());
        for it in &sc2.items {
            let jagua_rs::geometry::geo_enums::RotationRange::Discrete(angs) = it.allowed_orientations().rotations() else { panic!() };
            assert_eq!(angs.len(), 4);
        }
    }

    #[test]
    fn shelves_can_fit_a_diagonal_strip() {
        let mut inst = Inst::load("../data/stress/diagonal_only.json").unwrap();
        inst.l = 4400.;
        inst.w = 4400.;
        inst.rots = vec![0., 90., 180., 270.];
        assert!(inst.shelves().is_empty());
        inst.rots = vec![45., 225.];
        assert_eq!(inst.export(&inst.shelves()).0, 1);
    }
}

#[cfg(test)]
mod sampler_tests {
    use super::*;
    use jagua_rs::geometry::primitives::Rect;
    use rand::{SeedableRng, rngs::Xoshiro256PlusPlus};
    use sparrow::sample::{QUICK, uniform_sampler::UniformBBoxSampler};
    use std::sync::atomic::Ordering;

    #[test]
    fn cached_samples_follow_the_current_shape_and_container() {
        let a = Inst::load_rot("../data/stress/example.json", Some(vec![])).unwrap();
        let b = Inst::load_rot("../data/stress/concave.json", Some(vec![0., 180.])).unwrap();
        let sample = |item: &Item, width, cache| {
            let bounds = Rect::try_new(0., 0., width, 1000.).unwrap();
            QUICK.store(cache, Ordering::Relaxed);
            let sampler = UniformBBoxSampler::new(bounds, item, bounds).unwrap();
            QUICK.store(false, Ordering::Relaxed);
            let mut rng = Xoshiro256PlusPlus::seed_from_u64(23);
            (0..50).map(|_| sampler.sample(&mut rng)).collect::<Vec<_>>()
        };
        for (item, width) in [(&a.items[0], 600.), (&a.items[0], 800.),
                              (&b.items[0], 800.), (&a.items[0], 600.)] {
            assert_eq!(sample(item, width, false), sample(item, width, true));
        }
    }

    #[cfg(feature = "simd")]
    #[test]
    fn nfp45_evaluator_matches_fast_evaluator_across_all_8_angles() {
        use jagua_rs::probs::spp::entities::{SPPlacement, SPProblem};
        use rand::RngExt;
        use sparrow::eval::fast::FastEvaluator;
        use sparrow::eval::nfp45::{Nfp45Evaluator, Tables};
        use sparrow::eval::sample_eval::{SampleEval, SampleEvaluator};
        use sparrow::quantify::tracker::{CollisionTracker, Period};

        let inst = Inst::load_rot("../data/stress/concave.json", Some((0..8).map(|k| (45 * k) as f64).collect())).unwrap();
        let shapes: Vec<_> = inst.items.iter().map(|i| i.shape_cd().as_ref()).collect();
        let tab = Tables::new(&shapes, 8192.0).expect("NFP45 tables must build");
        let per = Period::new(900.0, inst.dmax + 2.0);
        let mut prob = SPProblem::new(inst.sp(2, per.container_width())).unwrap();
        let mut rng = Xoshiro256PlusPlus::seed_from_u64(77);
        for (i, p) in inst.pieces.iter().enumerate() {
            for _ in 0..(p.qty * 2) {
                let r = ((rng.random_range(0..8) * 45) as f32).to_radians();
                let x = per.m + rng.random_range(0.0..per.w);
                let y = rng.random_range(150.0..(inst.w as f32 - 150.0));
                prob.place_item(SPPlacement { item_idx: i, d_transf: DTransformation::new(r, (x, y)) });
            }
        }
        let mut ct = CollisionTracker::new(prob.layout());
        ct.period = Some(per);
        let keys: Vec<_> = prob.layout().placed_items().keys().collect();
        let mut checked = 0usize;
        let mut false_clear = 0usize;
        let mut false_hit = 0usize;
        let mut sum_rel = 0.0f64;
        let mut n_hit = 0usize;
        let mut worst = (0.0f32, 0.0f32, 0.0f32);
        for &pk in &keys {
            let item = prob.layout().placed_items()[pk].item();
            let mut ev_fast = FastEvaluator::new(prob.layout(), item, pk, &ct);
            let mut ev_nfp = Nfp45Evaluator::new(&tab, prob.layout(), item, pk, &ct).expect("45-deg layout");
            for r in 0..8 {
                let rad = ((r * 45) as f32).to_radians();
                for _ in 0..100 {
                    let dt = DTransformation::new(rad, (per.m + rng.random_range(0.0..per.w), rng.random_range(50.0..(inst.w as f32 - 50.0))));
                    let vf = match ev_fast.evaluate_sample(dt, None) { SampleEval::Collision { loss } => loss, SampleEval::Clear { .. } => 0.0, _ => f32::INFINITY };
                    let vn = match ev_nfp.evaluate_sample(dt, None) { SampleEval::Collision { loss } => loss, SampleEval::Clear { .. } => 0.0, _ => f32::INFINITY };
                    checked += 1;
                    if vf > 0.0 && vn == 0.0 { false_clear += 1; }
                    if vf == 0.0 && vn > 0.0 { false_hit += 1; }
                    if vf > 0.0 && vn > 0.0 {
                        let rel = (vf - vn).abs() / vf.max(1e-3);
                        sum_rel += rel as f64;
                        n_hit += 1;
                        if rel > worst.0 { worst = (rel, vf, vn); }
                    }
                }
            }
            // Also verify nfp45::losses matches fast::losses for this placed item.
            let mut lf = std::collections::HashMap::new();
            let cf = sparrow::eval::fast::losses(prob.layout(), pk, Some(per), |q, v| { lf.insert(q, v); });
            let mut ln = std::collections::HashMap::new();
            let cn = sparrow::eval::nfp45::losses(&tab, prob.layout(), pk, Some(per), &mut |q, v| { ln.insert(q, v); }).unwrap();
            assert!((cf - cn).abs() < 1e-2 * cf.max(1.0), "cont loss {cf} vs {cn}");
            for (&q, &vf) in &lf {
                let vn = ln.get(&q).copied().unwrap_or(0.0);
                assert!(vn > 0.0, "nfp45::losses missed collision {vf}");
                assert!((vf - vn).abs() / vf.max(1.0) < 0.05, "pair loss {vf} vs {vn}");
            }
        }
        let mean_rel = sum_rel / n_hit.max(1) as f64;
        eprintln!("NFP45 verified {checked} poses ({n_hit} hits) across 8 angles: false_clear={false_clear} false_hit={false_hit} mean_rel={mean_rel:.5} worst={worst:?} mem={} KB", tab.bytes() / 1024);
        assert_eq!(false_clear, 0, "NFP45 missed {false_clear}/{checked} real overlaps");
        assert!(false_hit * 200 < checked, "too many boundary false hits: {false_hit}/{checked}");
        assert!(mean_rel < 0.005, "mean loss interpolation error too large: {mean_rel:.5}");
    }
}
