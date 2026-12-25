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

pub struct Piece { pub id: String, pub qty: usize, pub verts: Vec<[f64; 2]>, pub radius: Option<f64> }

pub struct Inst {
    pub l: f64, pub w: f64, pub pieces: Vec<Piece>, pub set_area: f64, pub dmax: f32, /** smallest usable period */ pub min_w: f32,
    pub items: Vec<Arc<Item>>, base: Strip, /** allowed rotations, degrees; empty = free */ pub rots: Vec<f32>,
    tabs: [std::sync::OnceLock<crate::fix::Tab>; 2],
    /// see `global::Fit`
    pub fit: std::sync::OnceLock<Option<crate::global::Fit>>,
}

/// (piece type, pose) with the pose relative to the centred shape
pub type Pl = (usize, DTransformation);

/// (piece type, vertices, centre) on the fabric
pub type Shape = (usize, Vec<[f64; 2]>, [f64; 2]);

impl Inst {
    /// --rot 180: only multiples of 180 degrees (any step that divides 360); free: any angle; default: the `rotations` of the file
    pub fn load(path: &str) -> Result<Inst> {
        Self::load_rot(path, match arg("--rot").as_deref() {
            None | Some("file") => None,
            Some("free") => Some(vec![]),
            Some(s) => match s.parse::<u32>() {
                Ok(d) if d > 0 && 360 % d == 0 => Some((0..360 / d).map(|k| (k * d) as f64).collect()),
                _ => anyhow::bail!("--rot must be 'file', 'free' or a whole number of degrees dividing 360, got {s}"),
            },
        })
    }
    /// The allowed angle (degrees) that a search angle (radians) stands for, None when it is not allowed
    fn allowed(&self, a: f64) -> Option<f64> {
        let d = a.to_degrees();
        self.rots.iter().map(|r| *r as f64).find(|r| { let e = (d - r).rem_euclid(360.0); e.min(360.0 - e) < 1e-2 })
    }
    pub fn angle_ok(&self, p: &Pl) -> bool { self.rots.is_empty() || self.pieces[p.0].radius.is_some() || self.allowed(p.1.rotation() as f64).is_some() }
    /// f64 (sin, cos) of an angle of the search; f32 rounding of an allowed angle is removed, any other angle stays as it is
    fn sin_cos(&self, a: f64) -> (f64, f64) {
        match self.allowed(a).map(|r| (r, r.rem_euclid(360.0))) {
            None => a.sin_cos(),
            Some((_, 0.0)) => (0.0, 1.0), Some((_, 90.0)) => (1.0, 0.0), Some((_, 180.0)) => (0.0, -1.0), Some((_, 270.0)) => (-1.0, 0.0),
            Some((r, _)) => r.to_radians().sin_cos(),
        }
    }
    /// True when turning any allowed pose by 180 degrees is allowed too
    pub fn half_turn(&self) -> bool { self.rots.iter().all(|a| self.rots.iter().any(|b| { let e = (a + 180.0 - b).rem_euclid(360.0); e.min(360.0 - e) < 1e-3 })) }
    /// `rots`: overrides the allowed rotations of the file
    pub fn load_rot(path: &str, rots: Option<Vec<f64>>) -> Result<Inst> {
        let mut raw: Raw = serde_json::from_str(&std::fs::read_to_string(path)?)?;
        if let Some(r) = rots { raw.rotations = r; }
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
        Ok(Inst { tabs: Default::default(), fit: Default::default(), rots, min_w, l: raw.l, w: raw.w, pieces, set_area, dmax, items, base: sp.base_strip })
    }

    /// Outlines for the compaction: the simplified and inflated collision shapes, or the original ones (relative to the same centre)
    pub fn tab(&self, exact: bool) -> &crate::fix::Tab {
        self.tabs[exact as usize].get_or_init(|| crate::fix::Tab::new(self.items.iter().zip(&self.pieces).map(|(it, q)| {
            if !exact { return it.shape_cd().vertices().iter().map(|p| [p.0 as f64, p.1 as f64]).collect(); }
            let t = it.shape_orig().pre_transform.translation();
            let mut v: Vec<[f64; 2]> = q.verts.iter().map(|x| [x[0] + t.0 as f64, x[1] + t.1 as f64]).collect();
            v.dedup_by(|a, b| (a[0] - b[0]).hypot(a[1] - b[1]) < 1e-6);
            if (0..v.len()).map(|i| { let (a, b) = (v[i], v[(i + 1) % v.len()]); a[0] * b[1] - a[1] * b[0] }).sum::<f64>() < 0.0 { v.reverse(); }
            v
        })))
    }

    pub fn inner_l(&self) -> f32 { (self.l - 2.0 * PAD) as f32 }

    pub fn sp(&self, sets: usize, width: f32) -> SPInstance {
        let mut s = self.base; s.set_width(width);
        SPInstance::new(self.items.iter().zip(&self.pieces).map(|(i, p)| (i.clone(), p.qty * sets)).collect(), s)
    }

    /// Exact f64 positions of the original polygon for a pose
    pub fn place(&self, (idx, dt): &Pl) -> (Vec<[f64; 2]>, [f64; 2]) {
        let pre = self.items[*idx].shape_orig().pre_transform.translation();
        let (s, c) = self.sin_cos(dt.rotation() as f64);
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
        // per piece: rotate by 0 or 90 degrees; (verts, centre, width, height) with the box at the origin
        let pose = |p: &Piece, r: bool| {
            let f = |v: [f64; 2]| if r { [-v[1], v[0]] } else { v };
            let mut vs: Vec<[f64; 2]> = p.verts.iter().map(|v| f(*v)).collect();
            let (x0, y0, x1, y1) = match p.radius { Some(r) => (-r, -r, r, r), None => vs.iter().fold((f64::MAX, f64::MAX, f64::MIN, f64::MIN), |b, v| (b.0.min(v[0]), b.1.min(v[1]), b.2.max(v[0]), b.3.max(v[1]))) };
            for v in vs.iter_mut() { *v = [v[0] - x0, v[1] - y0]; }
            (vs, [-x0, -y0], x1 - x0, y1 - y0)
        };
        let mut best: (usize, Vec<Shape>) = (0, vec![]);
        for tall in [true, false] { // pieces upright (columns along the fabric) or lying down
            let ps: Vec<_> = self.pieces.iter().map(|p| {
                let quarter = self.rots.is_empty() || self.rots.iter().any(|r| (r.rem_euclid(180.0) - 90.0).abs() < 1e-3);
                let (a, b) = (pose(p, false), if quarter { pose(p, true) } else { pose(p, false) });
                let fits = |q: &(Vec<[f64; 2]>, [f64; 2], f64, f64)| q.2 <= self.l && q.3 <= self.w;
                let a_first = (a.3 >= a.2) == tall;
                let (x, y) = if a_first { (a, b) } else { (b, a) };
                if fits(&x) { Some(x) } else if fits(&y) { Some(y) } else { None }
            }).collect();
            if ps.iter().any(|p| p.is_none()) { continue; }
            let ps: Vec<_> = ps.into_iter().map(|p| p.unwrap()).collect();
            let mut ord: Vec<usize> = (0..ps.len()).collect();
            ord.sort_by(|a, b| ps[*b].2.total_cmp(&ps[*a].2));
            // columns of decreasing width, filled bottom-up
            let run = |n: usize, keep: bool| -> Option<Vec<Shape>> {
                let (mut x, mut cw, mut y, mut out) = (0.0, 0.0f64, 0.0, vec![]);
                for &i in &ord { for _ in 0..self.pieces[i].qty * n {
                    let p = &ps[i];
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
