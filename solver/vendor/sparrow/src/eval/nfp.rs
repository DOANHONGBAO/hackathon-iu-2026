//! Evaluator for pieces that are only turned by 0 or 180 degrees. Whether two pieces overlap, and the loss when they do, then depend only on
//! their offset, so both are looked up in a grid per pair of piece types. The overlap test is exact: cells on the border of the no-fit polygon
//! keep the lines that cross them. The loss is that of `fast.rs`, interpolated between the corners of a cell.
use crate::eval::fast::{self, Geo};
use crate::eval::sample_eval::{SampleEval, SampleEvaluator};
use crate::quantify::quantify_collision_poly_container;
use crate::quantify::tracker::{CollisionTracker, Period};
use jagua_rs::entities::{Item, Layout, PItemKey};
use jagua_rs::geometry::DTransformation;
use jagua_rs::geometry::primitives::{Rect, SPolygon};
use std::cell::RefCell;
use std::f32::consts::PI;
use std::sync::OnceLock;

/// Set once at the start of a run whose rules allow only 0 and 180 degrees
pub static TAB: OnceLock<Tables> = OnceLock::new();

/// Convex polygon: half-planes x * nx + y * ny <= c and its box
pub struct Poly { pub e: Vec<[f64; 3]>, pub bb: [f64; 4] }

/// Loss at the lower left corner of a cell; code of the cell: 0 = no overlap, 1 = overlap everywhere, else 2 + number of its first line in `hp`
#[derive(Clone, Copy, Default)]
struct Cell { v: f32, c: u32 }

pub struct Grid { x0: f32, y0: f32, inv: f32, nx: usize, ny: usize, cell: Vec<Cell>, /** nx, ny, c and 0; 1: last line of a convex part; 2: last line of the cell */ hp: Vec<[f32; 4]> }

/// Offsets below this (mm) between two outlines count as overlap: absorbs f32 rounding
const TOUCH: f64 = 5e-4;

impl Grid {
    /// `polys`: the offsets at which the pieces overlap, as a union of convex polygons; `loss` of an offset; about `cells` cells of at least 2 mm
    pub fn new(polys: &[Poly], cells: f64, loss: impl Fn(f32, f32) -> f32) -> Grid {
        let b = polys.iter().fold([f64::MAX, f64::MAX, f64::MIN, f64::MIN], |b, p| [b[0].min(p.bb[0]), b[1].min(p.bb[1]), b[2].max(p.bb[2]), b[3].max(p.bb[3])]);
        let (x0, y0) = ((b[0] - 0.01) as f32, (b[1] - 0.01) as f32); // the f32 values are the origin from here on
        let (w, t) = (b[2] + 0.01 - x0 as f64, b[3] + 0.01 - y0 as f64);
        let inv = (1.0 / (w * t / cells).sqrt().max(2.0)) as f32;
        let h = 1.0 / inv as f64;
        let (nx, ny) = ((w / h) as usize + 1, (t / h) as usize + 1);
        let s = nx + 1;
        let mut code = vec![0u32; s * (ny + 1)];
        let mut edge: Vec<(u32, u32)> = vec![]; // cells on the border of a part
        // lines relative to the origin, slightly moved out
        let e: Vec<Vec<[f64; 3]>> = polys.iter().map(|p| p.e.iter().map(|l| [l[0], l[1], l[2] + TOUCH - l[0] * x0 as f64 - l[1] * y0 as f64]).collect()).collect();
        for (k, (p, e)) in polys.iter().zip(&e).enumerate() {
            let row = |y: f64| (((y - y0 as f64) / h).floor().max(0.0) as usize).min(ny - 1);
            for j in row(p.bb[1] - 0.01)..=row(p.bb[3] + 0.01) {
                let (ya, yb) = (j as f64 * h, (j + 1) as f64 * h);
                let (mut t0, mut t1, mut f0, mut f1) = (0i64, nx as i64 - 1, 0i64, nx as i64 - 1); // cells that touch the part, cells inside it
                for l in e {
                    let (lo, hi) = ((l[1] * ya).min(l[1] * yb), (l[1] * ya).max(l[1] * yb));
                    if l[0].abs() < 1e-12 { if lo >= l[2] { t1 = -1; } if hi > l[2] { f1 = -1; } continue; }
                    let (a, b) = ((l[2] - lo) / l[0] / h, (l[2] - hi) / l[0] / h); // where the line leaves the row, in cells
                    if l[0] > 0.0 { t1 = t1.min(a.ceil() as i64 - 1); f1 = f1.min(b.floor() as i64 - 1); } else { t0 = t0.max(a.floor() as i64); f0 = f0.max(b.ceil() as i64); }
                }
                for i in t0..=t1 { let c = j * s + i as usize; if i >= f0 && i <= f1 { code[c] = 1; } else if code[c] != 1 { edge.push((c as u32, k as u32)); } }
            }
        }
        edge.retain(|q| code[q.0 as usize] != 1);
        edge.sort_unstable();
        let mut hp: Vec<[f32; 4]> = vec![];
        for g in edge.chunk_by(|a, b| a.0 == b.0) {
            let c = g[0].0 as usize;
            let (x, y) = ((c % s) as f64 * h, (c / s) as f64 * h);
            let at = hp.len();
            for &(_, k) in g {
                let n = hp.len();
                let (mut off, mut all) = (false, true);
                for l in &e[k as usize] {
                    let (a, b) = (l[0] * x, l[0] * (x + h)); let (p, q) = (l[1] * y, l[1] * (y + h));
                    if a.min(b) + p.min(q) >= l[2] { off = true; break; }
                    if a.max(b) + p.max(q) > l[2] { hp.push([l[0] as f32, l[1] as f32, l[2] as f32, 0.0]); all = false; }
                }
                if off { hp.truncate(n); } else if all { hp.truncate(at); code[c] = 1; break; } else { hp.last_mut().unwrap()[3] = 1.0; }
            }
            if hp.len() > at { hp.last_mut().unwrap()[3] = 2.0; code[c] = at as u32 + 2; }
        }
        let mut cell: Vec<Cell> = code.iter().map(|c| Cell { v: 0.0, c: *c }).collect();
        for j in 0..=ny { for i in 0..=nx {
            let near = [(0, 0), (1, 0), (0, 1), (1, 1)].iter().any(|(a, b)| i >= *a && j >= *b && code[(j - b) * s + i - a] != 0);
            if near { cell[j * s + i].v = loss((x0 as f64 + i as f64 * h) as f32, (y0 as f64 + j as f64 * h) as f32); }
        } }
        Grid { x0, y0, inv, nx, ny, cell, hp }
    }
    /// Loss at an offset, 0 without overlap
    #[inline(always)]
    pub fn at(&self, x: f32, y: f32) -> f32 {
        let (x, y) = (x - self.x0, y - self.y0);
        if !(x >= 0.0 && y >= 0.0) { return 0.0; }
        let (u, v) = (x * self.inv, y * self.inv);
        let (i, j) = (u as usize, v as usize);
        if i >= self.nx || j >= self.ny { return 0.0; }
        let s = self.nx + 1;
        let k = j * s + i;
        let (lo, hi) = (&self.cell[k..k + 2], &self.cell[k + s..k + s + 2]);
        if lo[0].c == 0 || (lo[0].c > 1 && !self.inside(lo[0].c as usize - 2, x, y)) { return 0.0; }
        let (u, v) = (u - i as f32, v - j as f32);
        let a = lo[0].v + u * (lo[1].v - lo[0].v);
        let b = hi[0].v + u * (hi[1].v - hi[0].v);
        a + v * (b - a)
    }
    /// Whether any of the convex parts that cross a cell contains the point
    #[inline(always)]
    fn inside(&self, at: usize, x: f32, y: f32) -> bool {
        let mut all = true;
        for l in &self.hp[at..] {
            all &= l[0] * x + l[1] * y < l[2];
            if l[3] != 0.0 { if all { return true; } if l[3] == 2.0 { return false; } all = true; }
        }
        false
    }
    pub fn bytes(&self) -> usize { self.cell.len() * 8 + self.hp.len() * 16 }
}

/// Grids of all pairs of piece types a <= b, for equal and for opposite angles; per type its box at 0 and at 180 degrees and its loss factor
pub struct Tables { n: usize, bb: Vec<[[f32; 4]; 2]>, pen: Vec<f32>, grid: Vec<Option<Grid>> }

impl Tables {
    /// `polys(a, b, r)`: offsets of b (turned by 180 degrees when r is -1) from a at which they overlap
    pub fn new(shapes: &[&SPolygon], cells: f64, polys: impl Fn(usize, usize, f64) -> Vec<Poly> + Sync) -> Tables {
        use rayon::prelude::*;
        let n = shapes.len();
        let geo: Vec<[Geo; 2]> = shapes.iter().map(|s| { let mut a = Geo::default(); a.load(s); let mut b = a.clone(); b.rotate_from(&a, (0.0, -1.0)); [a, b] }).collect();
        let grid = (0..2 * n * n).into_par_iter().map(|i| {
            let (a, b, r) = (i / 2 / n, i / 2 % n, i % 2);
            (a <= b).then(|| Grid::new(&polys(a, b, if r == 0 { 1.0 } else { -1.0 }), cells, |x, y| fast::quantify(&geo[a][0], (-x, -y), &geo[b][r], f32::INFINITY).unwrap()))
        }).collect();
        Tables { n, bb: geo.iter().map(|g| [g[0].bb, g[1].bb]).collect(), pen: geo.iter().map(|g| g[0].pen).collect(), grid }
    }
    /// Grid of a piece (type a, turned or not) against another one, and the factor from its offset (piece - other) to the grid
    #[inline(always)]
    fn pick(&self, a: usize, ra: usize, b: usize, rb: usize) -> (u32, f32) {
        let r = (ra != rb) as usize;
        if a <= b { ((2 * (a * self.n + b) + r) as u32, if ra == 0 { -1.0 } else { 1.0 }) } else { ((2 * (b * self.n + a) + r) as u32, if rb == 0 { 1.0 } else { -1.0 }) }
    }
    /// Loss of piece a against piece b (type, turned, position), 0 without overlap
    pub fn loss(&self, (a, ra, p): (usize, usize, (f32, f32)), (b, rb, q): (usize, usize, (f32, f32))) -> f32 {
        let (g, s) = self.pick(a, ra, b, rb);
        self.grid[g as usize].as_ref().unwrap().at(s * (p.0 - q.0), s * (p.1 - q.1))
    }
    pub fn bytes(&self) -> usize { self.grid.iter().flatten().map(|g| g.bytes()).sum() }
}

/// 0 or 1 for an angle of 0 or 180 degrees
#[inline(always)]
pub fn turned(a: f32) -> Option<usize> {
    let a = a.abs();
    if a < 1e-3 { Some(0) } else if (a - PI).abs() < 1e-3 { Some(1) } else if (a - 2.0 * PI).abs() < 1e-3 { Some(0) } else { None }
}

/// Another piece or one of its images: position, weight, and per angle of the moving piece the grid and its factor
#[derive(Clone, Copy)]
struct Ent { x: f32, y: f32, w: f32, g: [(u32, f32); 2] }
#[derive(Default)]
struct Scratch { bx: [Vec<f32>; 4], ent: Vec<Ent> }
thread_local! { static SCR: RefCell<Vec<Scratch>> = const { RefCell::new(vec![]) }; }

pub struct NfpEvaluator<'a> { t: &'a Tables, s: Scratch, ty: usize, cont: Rect, wc: f32, pen2: f32, period: Option<Period>, n: usize }

impl<'a> NfpEvaluator<'a> {
    /// None when some piece has another angle
    pub fn new(t: &'a Tables, l: &Layout, item: &Item, me: PItemKey, ct: &CollisionTracker) -> Option<Self> {
        let c = crate::prof::now();
        let mut s = SCR.with_borrow_mut(|v| v.pop()).unwrap_or_default();
        for b in &mut s.bx { b.clear(); }
        s.ent.clear();
        let (ty, p) = (item.idx(), ct.period);
        let (lo, hi) = match p { Some(p) => (p.m - p.d, p.m + p.w + p.d), None => (f32::MIN, f32::MAX) };
        for (pk, pi) in l.placed_items() {
            if pk == me { continue; }
            let (b, d) = (pi.item().idx(), pi.d_transf());
            let r = turned(d.rotation())?;
            let (bb, (x, y), w) = (t.bb[b][r], d.translation(), ct.get_pair_weight(me, pk));
            let g = [t.pick(ty, 0, b, r), t.pick(ty, 1, b, r)];
            for o in std::iter::once(0.0).chain(p.iter().flat_map(|p| p.offsets())) {
                let x = x + o;
                if bb[2] + x < lo || bb[0] + x > hi { continue; }
                for (v, x) in s.bx.iter_mut().zip([bb[0] + x, bb[1] + y, bb[2] + x, bb[3] + y]) { v.push(x); }
                s.ent.push(Ent { x, y, w, g });
            }
        }
        fast::pad(&mut s.bx);
        crate::prof::add(11, c);
        Some(Self { t, s, ty, cont: l.container().outer_cd().bbox(), wc: ct.get_container_weight(me), pen2: t.pen[ty] * t.pen[ty], period: p, n: 0 })
    }
    #[inline(always)]
    fn eval(&mut self, dt: DTransformation, ub: Option<SampleEval>) -> SampleEval {
        self.n += 1;
        let bound = match ub { Some(SampleEval::Collision { loss }) => loss, Some(SampleEval::Clear { .. }) => 0.0, _ => f32::INFINITY };
        let dt = match self.period { Some(p) => p.wrap(dt), None => dt };
        let (d, r) = (dt.translation(), turned(dt.rotation()).expect("an angle of 0 or 180 degrees"));
        let g = self.t.bb[self.ty][r];
        let bb = [g[0] + d.0, g[1] + d.1, g[2] + d.0, g[3] + d.1];
        let (mut loss, mut any) = fast::outside(bb, self.cont, self.period, self.pen2 * self.wc);
        if loss > bound { return SampleEval::Invalid; }
        let mut c = [0u32; 256];
        let n = fast::overlapping(&self.s.bx, bb, &mut c);
        for &i in &c[..n] {
            let e = &self.s.ent[i as usize];
            let (k, s) = e.g[r];
            let v = self.t.grid[k as usize].as_ref().unwrap().at(s * (d.0 - e.x), s * (d.1 - e.y));
            if v > 0.0 { any = true; loss += v * e.w; if loss > bound { return SampleEval::Invalid; } }
        }
        if any { SampleEval::Collision { loss } } else { SampleEval::Clear { loss: 0.0 } }
    }
}

impl Drop for NfpEvaluator<'_> {
    fn drop(&mut self) { let s = std::mem::take(&mut self.s); SCR.with_borrow_mut(|v| v.push(s)); }
}

impl SampleEvaluator for NfpEvaluator<'_> {
    fn evaluate_sample(&mut self, dt: DTransformation, ub: Option<SampleEval>) -> SampleEval {
        let t = crate::prof::now();
        let r = self.eval(dt, ub);
        crate::prof::add(1, t);
        r
    }
    fn n_evals(&self) -> usize { self.n }
}

/// The same as `fast::losses`; None when some piece has another angle
pub fn losses(t: &Tables, l: &Layout, pk: PItemKey, p: Option<Period>, f: &mut impl FnMut(PItemKey, f32)) -> Option<f32> {
    let pi = &l.placed_items()[pk];
    let (ty, dt, sh) = (pi.item().idx(), pi.d_transf(), pi.shape());
    let (d, r) = (dt.translation(), turned(dt.rotation())?);
    let g = t.bb[ty][r];
    let bb = [g[0] + d.0, g[1] + d.1, g[2] + d.0, g[3] + d.1];
    if l.placed_items().values().any(|q| turned(q.d_transf().rotation()).is_none()) { return None; }
    let mut cont = p.map_or(0.0, |p| p.self_loss(sh));
    let c = l.container().outer_cd().bbox();
    if !(c.x_min < bb[0] && bb[2] < c.x_max && c.y_min < bb[1] && bb[3] < c.y_max) { cont += quantify_collision_poly_container(sh, c); }
    for (k, q) in l.placed_items() {
        if k == pk { continue; }
        let (b, e) = (q.item().idx(), q.d_transf());
        let ((x, y), rb) = (e.translation(), turned(e.rotation()).unwrap());
        let gb = t.bb[b][rb];
        if bb[1] > gb[3] + y || bb[3] < gb[1] + y { continue; }
        let mut v = 0.0;
        for o in std::iter::once(0.0).chain(p.iter().flat_map(|p| p.offsets())) {
            if bb[0] - o > gb[2] + x || bb[2] - o < gb[0] + x { continue; }
            v += t.loss((ty, r, d), (b, rb, (x + o, y)));
        }
        if v > 0.0 { f(k, v); }
    }
    Some(cont)
}
