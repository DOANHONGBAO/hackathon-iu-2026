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
pub const PAD: f64 = 0.01; // keep this far from the fabric edge, then shift back

#[derive(Deserialize)]
struct RawPiece { id: String, quantity: usize, vertices: Option<Vec<[f64; 2]>>, radius: Option<f64> }
#[derive(Deserialize)]
struct Raw { #[serde(rename = "L")] l: f64, #[serde(rename = "W")] w: f64, pieces: Vec<RawPiece> }

pub struct Piece { pub id: String, pub qty: usize, pub verts: Vec<[f64; 2]>, pub radius: Option<f64> }

pub struct Inst {
    pub rot: Rot, pub l: f64, pub w: f64, pub pieces: Vec<Piece>, pub set_area: f64, pub dmax: f32, /** smallest usable period */ pub min_w: f32,
    pub items: Vec<Arc<Item>>, base: Strip,
}

/// Allowed piece rotations, relative to the orientation in the input file. Mirroring is never allowed.
#[derive(Clone, Copy, PartialEq, Debug)]
pub enum Rot { Free, /** multiples of 360/count degrees */ Step(u32) }

impl Rot {
    /// "free" or a step in degrees that divides 360 (180 -> {0, 180})
    pub fn parse(s: &str) -> Result<Rot> {
        if s == "free" { return Ok(Rot::Free); }
        match s.parse::<u32>() {
            Ok(d) if d > 0 && 360 % d == 0 => Ok(Rot::Step(360 / d)),
            _ => anyhow::bail!("--rot must be 'free' or a whole number of degrees dividing 360, got {s}"),
        }
    }

    /// Random allowed angle in radians
    pub fn random(self, rng: &mut impl rand::RngExt) -> f32 {
        match self { Rot::Free => rng.random_range(0.0..6.28), Rot::Step(n) => std::f32::consts::TAU * rng.random_range(0..n) as f32 / n as f32 }
    }

    /// f64 (sin, cos) of an angle the search produced; a stepped angle is snapped to its exact value first
    fn sin_cos(self, a: f64) -> (f64, f64) {
        let Rot::Step(n) = self else { return a.sin_cos() };
        let k = (a / std::f64::consts::TAU * n as f64).round().rem_euclid(n as f64) as u32;
        match (4 * k % n == 0).then(|| 4 * k / n) { Some(0) => (0.0, 1.0), Some(1) => (1.0, 0.0), Some(2) => (0.0, -1.0), Some(3) => (-1.0, 0.0), _ => (std::f64::consts::TAU * k as f64 / n as f64).sin_cos() }
    }
}

/// (piece type, pose) with the pose relative to the centred shape
pub type Pl = (usize, DTransformation);

/// (piece type, vertices, centre) on the fabric
pub type Shape = (usize, Vec<[f64; 2]>, [f64; 2]);

impl Inst {
    pub fn load(path: &str, rot: Rot) -> Result<Inst> {
        let raw: Raw = serde_json::from_str(&std::fs::read_to_string(path)?)?;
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
        let rotation = match rot {
            Rot::Free => serde_json::json!({"mode": "continuous"}),
            Rot::Step(n) => serde_json::json!({"mode": "discrete", "angles": (0..n).map(|k| k as f64 * 360.0 / n as f64).collect::<Vec<_>>()}),
        };
        let ext = serde_json::json!({"name": "x", "min_item_separation": SEP, "strip_height": raw.w - 2.0 * PAD,
            "items": pieces.iter().enumerate().map(|(i, p)| serde_json::json!({"id": i, "demand": p.qty.max(1),
                "orientation": {"rotation": rotation},
                "shape": {"type": "simple_polygon", "data": p.verts}})).collect::<Vec<_>>()});
        let ext: ExtSPInstance = serde_json::from_value(ext)?;
        let c = DEFAULT_SPARROW_CONFIG;
        let imp = Importer::new(c.cde_config, c.poly_simpl_tolerance, c.narrow_concavity_cutoff_ratio);
        let sp = jagua_rs::probs::spp::io::import_instance(&imp, &ext)?;
        let items: Vec<_> = sp.items.iter().map(|(i, _)| i.clone()).collect();
        let dmax = items.iter().map(|i| i.shape_cd().diameter()).fold(0.0, f32::max);
        // every piece must fit on the cylinder in some allowed rotation, with room to spare
        let angles: Vec<f32> = match rot {
            Rot::Free => (0..90).map(|a| a as f32 * std::f32::consts::PI / 90.0).collect(),
            Rot::Step(n) => (0..n).map(|k| std::f32::consts::TAU * k as f32 / n as f32).collect(),
        };
        let spare: f32 = std::env::var("MINW").ok().and_then(|v| v.parse().ok()).unwrap_or(1.1);
        let min_w = items.iter().map(|i| angles.iter().map(|a| {
            let (s, c) = a.sin_cos();
            let (lo, hi) = i.shape_cd().vertices().iter().map(|p| p.0 * c - p.1 * s).fold((f32::MAX, f32::MIN), |(l, h), x| (l.min(x), h.max(x)));
            hi - lo
        }).fold(f32::MAX, f32::min)).fold(0.0, f32::max) * spare.max(1.0) + 2.0;
        Ok(Inst { rot, min_w, l: raw.l, w: raw.w, pieces, set_area, dmax, items, base: sp.base_strip })
    }

    pub fn inner_l(&self) -> f32 { (self.l - 2.0 * PAD) as f32 }

    pub fn sp(&self, sets: usize, width: f32) -> SPInstance {
        let mut s = self.base; s.set_width(width);
        SPInstance::new(self.items.iter().zip(&self.pieces).map(|(i, p)| (i.clone(), p.qty * sets)).collect(), s)
    }

    /// Exact f64 positions of the original polygon for a pose
    pub fn place(&self, (idx, dt): &Pl) -> (Vec<[f64; 2]>, [f64; 2]) {
        let pre = self.items[*idx].shape_orig().pre_transform.translation();
        let (s, c) = self.rot.sin_cos(dt.rotation() as f64);
        let (tx, ty) = dt.translation();
        let f = |x: f64, y: f64| {
            let (x, y) = (x + pre.0 as f64, y + pre.1 as f64);
            [c * x - s * y + tx as f64 + PAD, s * x + c * y + ty as f64 + PAD]
        };
        (self.pieces[*idx].verts.iter().map(|v| f(v[0], v[1])).collect(), f(0.0, 0.0))
    }

    /// Exact f64 shapes of a layout
    pub fn shapes(&self, pls: &[Pl]) -> Vec<Shape> { pls.iter().map(|p| { let (v, c) = self.place(p); (p.0, v, c) }).collect() }

    /// False when some piece cannot lie inside the fabric at any allowed angle, so that no set fits.
    /// Free rotation is left to the search.
    pub fn can_fit(&self) -> bool {
        let Rot::Step(n) = self.rot else { return true };
        self.pieces.iter().filter(|p| p.qty > 0).all(|p| match p.radius {
            Some(r) => 2.0 * r <= self.l.min(self.w),
            None => (0..n).any(|k| {
                let (s, c) = self.rot.sin_cos(std::f64::consts::TAU * k as f64 / n as f64);
                let ext = |a: f64, b: f64| { let (lo, hi) = p.verts.iter().map(|v| v[0] * a + v[1] * b).fold((f64::MAX, f64::MIN), |(l, h), x| (l.min(x), h.max(x))); hi - lo };
                ext(c, -s) <= self.l && ext(s, c) <= self.w
            }),
        })
    }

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
                let quarter = p.radius.is_some() || match self.rot { Rot::Free => true, Rot::Step(n) => n % 4 == 0 };
                let (a, b) = (pose(p, false), pose(p, quarter));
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
