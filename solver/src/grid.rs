//! Block layouts on a coarse grid when pieces only turn by 180 degrees. For every pair of piece types the fit at every relative position is known
//! beforehand, so a piece can be put at the best of all positions of the block. Pairs and clusters that fit well form by themselves.
//! Only symmetric blocks: every piece at 0 degrees has an image at 180 degrees, so the state holds the pieces at 0 degrees only.
use crate::inst::{Inst, Pl, SEP};
use jagua_rs::Instant;
use jagua_rs::geometry::DTransformation;
use rand::rngs::Xoshiro256PlusPlus as Rng;
use rand::{RngExt, SeedableRng};

/// Filled cells of a shape per row: columns a..b. The grid is laid through the piece's origin, so a half turn maps cells to cells
#[derive(Clone)]
struct Mask { y0: i32, rows: Vec<Vec<(i32, i32)>> }
impl Mask {
    fn new(lo: (f32, f32), hi: (f32, f32), g: f32, inside: impl Fn(f32, f32) -> bool) -> Mask {
        let (x0, x1, y0, y1) = ((lo.0 / g).floor() as i32, (hi.0 / g).ceil() as i32, (lo.1 / g).floor() as i32, (hi.1 / g).ceil() as i32);
        let rows = (y0..y1).map(|r| {
            let (mut v, mut from) = (vec![], None);
            for c in x0..=x1 {
                let f = c < x1 && inside((c as f32 + 0.5) * g, (r as f32 + 0.5) * g);
                match (f, from) { (true, None) => from = Some(c), (false, Some(a)) => { v.push((a, c)); from = None; } _ => {} }
            }
            v
        }).collect();
        Mask { y0, rows }
    }
    fn turned(&self) -> Mask { Mask { y0: -self.y0 - self.rows.len() as i32, rows: self.rows.iter().rev().map(|r| r.iter().rev().map(|(a, b)| (-b, -a)).collect()).collect() } }
    fn cols(&self) -> (i32, i32) { self.rows.iter().flatten().fold((i32::MAX, i32::MIN), |a, r| (a.0.min(r.0), a.1.max(r.1))) }
}

/// Values for shape b at every displacement (x0 + column, y0 + row) from shape a
struct Map { x0: i32, y0: i32, w: usize, v: Vec<i32> }
impl Map {
    /// `f` x number of common cells, for each pair of masks, summed up. The first pair has to be the largest one
    fn new(parts: &[(&Mask, &Mask, i32)]) -> Map {
        let (a, b, _) = parts[0];
        let ((a0, a1), (b0, b1)) = (a.cols(), b.cols());
        let (x0, y0) = (a0 - b1, a.y0 - (b.y0 + b.rows.len() as i32 - 1));
        let (w, h) = ((a1 - b0 - x0 + 2) as usize, a.rows.len() + b.rows.len() - 1);
        let mut v = vec![0i32; w * h];
        for (a, b, f) in parts {
            for (i, ra) in a.rows.iter().enumerate() { for (j, rb) in b.rows.iter().enumerate() {
                let r = (a.y0 + i as i32 - b.y0 - j as i32 - y0) as usize * w;
                // the common length of two intervals is piecewise linear in the displacement: only its bends are stored
                for (p, q) in ra { for (s, t) in rb { for (at, k) in [(p - t, 1), (p - s, -1), (q - t, -1), (q - s, 1)] { let c = (at + 1 - x0) as usize; if c < w { v[r + c] += k * f; } } } }
            } }
        }
        for r in v.chunks_exact_mut(w) { for _ in 0..2 { let mut s = 0; for x in r.iter_mut() { s += *x; *x = s; } } }
        Map { x0, y0, w, v }
    }
    fn at(&self, dx: i32, dy: i32) -> i32 {
        let (c, r) = (dx - self.x0, dy - self.y0);
        if c < 0 || r < 0 || c as usize >= self.w { 0 } else { self.v.get(r as usize * self.w + c as usize).copied().unwrap_or(0) }
    }
}

/// Fit of all pairs of piece types: cells that both pieces come close to (long narrow gaps are good) minus `beta` x cells that both cover
pub struct Maps { g: f32, n: usize, /** type a at 0 or 180 degrees, type b at 0 degrees */ pair: Vec<[Map; 2]>, /** common cells only */ over: Vec<[Map; 2]>, /** per type: cells near the piece in every row */ near: Vec<(i32, Vec<i32>)>, /** lowest and highest y */ y: Vec<(f32, f32)>, area: Vec<f32> }

impl Maps {
    /// `g`: size of a cell (mm); `r`: two outlines within 2 r of each other count as close; `beta`: price of an overlap. None unless only 0 and 180
    /// degrees are allowed
    pub fn new(inst: &Inst, g: f32, r: f32, beta: i32) -> Option<Maps> {
        if inst.rots.len() != 2 || inst.rots.iter().any(|a| crate::fix::sign((*a as f64).to_radians()).is_none()) { return None; }
        let n = inst.items.len();
        let (mut body, mut wide, mut y) = (vec![], vec![], vec![]);
        for it in &inst.items {
            let v: Vec<(f32, f32)> = it.shape_cd().vertices().iter().map(|p| (p.0, p.1)).collect();
            let (lo, hi) = v.iter().fold(((f32::MAX, f32::MAX), (f32::MIN, f32::MIN)), |(a, b), p| ((a.0.min(p.0), a.1.min(p.1)), (b.0.max(p.0), b.1.max(p.1))));
            let inside = |x: f32, y: f32| { let mut o = false; for i in 0..v.len() { let (a, b) = (v[i], v[(i + 1) % v.len()]); if (a.1 > y) != (b.1 > y) && x < (b.0 - a.0) * (y - a.1) / (b.1 - a.1) + a.0 { o = !o; } } o };
            let close = |x: f32, y: f32| inside(x, y) || (0..v.len()).any(|i| {
                let (a, b) = (v[i], v[(i + 1) % v.len()]); let (ex, ey) = (b.0 - a.0, b.1 - a.1);
                let t = (((x - a.0) * ex + (y - a.1) * ey) / (ex * ex + ey * ey).max(1e-9)).clamp(0.0, 1.0);
                (x - a.0 - t * ex).powi(2) + (y - a.1 - t * ey).powi(2) <= r * r
            });
            body.push(Mask::new(lo, hi, g, inside));
            wide.push(Mask::new((lo.0 - r, lo.1 - r), (hi.0 + r, hi.1 + r), g, close));
            y.push((lo.1, hi.1));
        }
        let (tb, tw): (Vec<Mask>, Vec<Mask>) = (body.iter().map(Mask::turned).collect(), wide.iter().map(Mask::turned).collect());
        let all = |f: &dyn Fn(usize, usize) -> [Map; 2]| (0..n * n).map(|k| f(k / n, k % n)).collect();
        let pair = all(&|a, b| [Map::new(&[(&wide[a], &wide[b], 1), (&body[a], &body[b], -beta)]), Map::new(&[(&tw[a], &wide[b], 1), (&tb[a], &body[b], -beta)])]);
        let over = all(&|a, b| [Map::new(&[(&body[a], &body[b], 1)]), Map::new(&[(&tb[a], &body[b], 1)])]);
        let near = wide.iter().map(|m| (m.y0, m.rows.iter().map(|r| r.iter().map(|(a, b)| b - a).sum()).collect())).collect();
        Some(Maps { g, n, pair, over, near, y, area: inst.items.iter().map(|i| i.area()).collect() })
    }
}

/// One symmetric block; pieces (type, column, row) at 0 degrees, the image of (i, j) is at (-i, h - j) and 180 degrees
#[derive(Clone)]
pub struct Grid<'a> { m: &'a Maps, w: i32, h: i32, y0: f32, /** per type: fit with the fabric edges by row */ edge: Vec<Vec<i32>>, /** allowed rows */ rows: Vec<(i32, i32)>, pub p: Vec<(usize, i32, i32)>, pub fit: f64 }

const NO: i32 = i32::MIN / 2;

impl<'a> Grid<'a> {
    /// Empty block of about `w` mm
    pub fn new(inst: &Inst, m: &'a Maps, w: f32) -> Grid<'a> {
        let top = (inst.w - 2.0 * crate::inst::PAD) as f32;
        let h = (top / m.g).floor() as i32;
        let y0 = (top - h as f32 * m.g) / 2.0;
        let lo = SEP / 2.0 + 0.01;
        let r = 2.0 * m.g;
        let edge = m.near.iter().map(|(n0, c)| (0..=h).map(|j| c.iter().enumerate().map(|(k, c)| {
            let y = y0 + (j + n0 + k as i32) as f32 * m.g + 0.5 * m.g;
            if (y - lo).abs() < r || (top - lo - y).abs() < r { *c } else { 0 }
        }).sum()).collect()).collect();
        let rows = m.y.iter().map(|(a, b)| (((lo - a - y0) / m.g - 0.5).ceil() as i32, ((top - lo - b - y0) / m.g + 0.5).floor() as i32)).map(|(a, b)| (a.max(0), b.min(h))).collect();
        Grid { m, w: (w / m.g).round().max(1.0) as i32, h, y0, edge, rows, p: vec![], fit: 0.0 }
    }
    pub fn width(&self) -> f32 { self.w as f32 * self.m.g }

    fn wrapped(&self, m: &Map, dx: i32, dy: i32) -> i32 {
        let mut d = m.x0 + (dx - m.x0).rem_euclid(self.w); let mut s = 0;
        while d < m.x0 + m.w as i32 { s += m.at(d, dy); d += self.w; }
        s
    }
    /// Fit of a piece with its own image and the fabric edges, half of the pair's total
    fn own(&self, (t, i, j): (usize, i32, i32)) -> f64 { self.edge[t][j as usize] as f64 + 0.5 * self.wrapped(&self.m.pair[t * self.m.n + t][1], 2 * i, 2 * j - self.h) as f64 }
    /// Fit of a piece with all others and itself
    fn value(&self, q: (usize, i32, i32)) -> f64 {
        self.own(q) + self.p.iter().map(|o| { let m = &self.m.pair[o.0 * self.m.n + q.0]; self.wrapped(&m[0], q.1 - o.1, q.2 - o.2) + self.wrapped(&m[1], q.1 + o.1, q.2 + o.2 - self.h) }).sum::<i32>() as f64
    }
    /// Cells covered twice in the whole block
    pub fn overlap(&self) -> i64 {
        let mut s = 0;
        for (x, q) in self.p.iter().enumerate() {
            s += self.wrapped(&self.m.over[q.0 * self.m.n + q.0][1], 2 * q.1, 2 * q.2 - self.h) as i64;
            for o in &self.p[..x] { let m = &self.m.over[o.0 * self.m.n + q.0]; s += 2 * (self.wrapped(&m[0], q.1 - o.1, q.2 - o.2) + self.wrapped(&m[1], q.1 + o.1, q.2 + o.2 - self.h)) as i64; }
        }
        s
    }

    /// Best position of a piece of type `t` in the whole block; not within `ban`.2 cells of (`ban`.0, `ban`.1). `v`: scratch space
    fn best(&self, t: usize, ban: Option<(i32, i32, i32)>, v: &mut Vec<i32>) -> ((usize, i32, i32), f64) {
        let (w, n) = (self.w as usize, self.m.n);
        let (r0, r1) = self.rows[t];
        v.clear(); v.resize(w * (r1 - r0 + 1).max(1) as usize, 0);
        let mut add = |m: &Map, i: i32, j: i32| {
            for (r, row) in m.v.chunks_exact(m.w).enumerate() {
                let y = j + m.y0 + r as i32;
                if y < r0 || y > r1 { continue; }
                let line = &mut v[(y - r0) as usize * w..][..w];
                let (mut c, mut row) = ((i + m.x0).rem_euclid(w as i32) as usize, row);
                while !row.is_empty() {
                    let k = row.len().min(w - c);
                    for (a, b) in line[c..c + k].iter_mut().zip(&row[..k]) { *a += *b; }
                    row = &row[k..]; c = 0;
                }
            }
        };
        for o in &self.p { let m = &self.m.pair[o.0 * n + t]; add(&m[0], o.1, o.2); add(&m[1], -o.1, self.h - o.2); }
        // the image of the piece itself moves twice as fast in the opposite direction
        let own = &self.m.pair[t * n + t][1];
        let (mut b, mut at) = (f64::MIN, (t, 0, r0));
        for y in r0..=r1 {
            let line = &v[(y - r0) as usize * w..][..w];
            let e = self.edge[t][y as usize] as f64;
            let dy = 2 * y - self.h;
            let near = dy >= own.y0 && ((dy - own.y0) as usize) < own.v.len() / own.w;
            // without the image the row's largest value is an upper bound of what the image can add to: at most the width of its row
            let top = line.iter().fold(NO, |a, b| a.max(*b)) as f64 + e;
            let most = if near { 0.5 * own.v[(dy - own.y0) as usize * own.w..][..own.w].iter().fold(0, |a, b| a.max(*b)) as f64 * (1.0 + (own.w / w) as f64) } else { 0.0 };
            if top + most <= b { continue; }
            for (i, x) in line.iter().enumerate() {
                let z = *x as f64 + e;
                if z + most <= b { continue; }
                let z = if near { z + 0.5 * self.wrapped(own, 2 * i as i32, dy) as f64 } else { z };
                if z > b {
                    if let Some((bi, bj, br)) = ban { let d = (i as i32 - bi).rem_euclid(self.w); if d.min(self.w - d) <= br && (y - bj).abs() <= br { continue; } }
                    b = z; at = (t, i as i32, y);
                }
            }
        }
        (at, b)
    }

    fn insert(&mut self, t: usize, ban: Option<(i32, i32, i32)>, v: &mut Vec<i32>) { let (q, f) = self.best(t, ban, v); self.p.push(q); self.fit += f; }
    fn remove(&mut self, x: usize) -> (usize, i32, i32) { let q = self.p.swap_remove(x); self.fit -= self.value(q); q }

    /// Fills an empty block: the first piece at random, then always one of the larger pieces left, where it fits best
    pub fn build(&mut self, mut types: Vec<usize>, rng: &mut Rng) {
        let mut v = vec![];
        let key: Vec<f32> = self.m.area.iter().map(|a| a * rng.random_range(0.6..1.4)).collect();
        types.sort_by(|a, b| key[*b].total_cmp(&key[*a]));
        for (x, t) in types.into_iter().enumerate() {
            if x == 0 { let q = (t, rng.random_range(0..self.w), rng.random_range(self.rows[t].0..=self.rows[t].1.max(self.rows[t].0))); self.fit += self.value(q); self.p.push(q); } else { self.insert(t, None, &mut v); }
        }
    }

    /// Takes a few neighbouring pieces out and puts each back where it fits best, over and over (simulated annealing on the fit). Returns the number of moves
    pub fn improve(&mut self, rng: &mut Rng, end: Instant, temp: (f64, f64)) -> usize {
        let (t0, mut v, mut best, mut n) = (Instant::now(), vec![], self.clone(), 0);
        let total = end.saturating_duration_since(t0).as_secs_f64().max(1e-6);
        while self.p.len() > 1 {
            let s = t0.elapsed().as_secs_f64() / total;
            if s >= 1.0 { break; }
            let t = temp.0 * (temp.1 / temp.0).powf(s);
            n += 1;
            let old = (self.p.clone(), self.fit);
            // around a random piece, or around the worst of a few
            let k = if rng.random_bool(0.5) { 1 } else { 4 };
            let c = (0..k).map(|_| rng.random_range(0..self.p.len())).map(|x| { let q = self.p[x]; (x, if k > 1 { self.value(q) / self.m.area[q.0] as f64 } else { 0.0 }) }).min_by(|a, b| a.1.total_cmp(&b.1)).unwrap().0;
            let q = self.p[c];
            let dist = |o: &(usize, i32, i32)| [(o.1, o.2), (-o.1, self.h - o.2)].iter().map(|(i, j)| { let d = (i - q.1).rem_euclid(self.w); let d = d.min(self.w - d); d * d + (j - q.2) * (j - q.2) }).min().unwrap();
            let mut near: Vec<(i32, usize)> = self.p.iter().enumerate().map(|(x, o)| (dist(o), x)).collect();
            near.sort_unstable();
            let m = rng.random_range(1..=(self.p.len() / 6).clamp(3, 7)).min(self.p.len() - 1);
            let mut take: Vec<usize> = near[..m].iter().map(|x| x.1).collect();
            take.sort_unstable_by(|a, b| b.cmp(a));
            let mut out: Vec<((usize, i32, i32), f32)> = take.into_iter().map(|x| self.remove(x)).map(|q| (q, 0.0)).collect();
            for o in out.iter_mut() { o.1 = self.m.area[o.0.0] * rng.random_range(0.5..1.5); }
            out.sort_by(|a, b| b.1.total_cmp(&a.1));
            for (x, (q, _)) in out.iter().enumerate() {
                let ban = (m == 1 || x == 0 && rng.random_bool(0.5)).then_some((q.1, q.2, 8));
                self.insert(q.0, ban, &mut v);
            }
            if self.fit < old.1 + t * rng.random::<f64>().max(1e-12).ln() { (self.p, self.fit) = old; }
            if self.fit > best.fit + 1e-6 { best.p.clone_from(&self.p); best.fit = self.fit; }
        }
        *self = best;
        n
    }

    /// Makes the period `n` cells shorter at a random place; pieces next to it may overlap a little afterwards
    fn shrink(&mut self, n: i32, rng: &mut Rng) {
        for _ in 0..n {
            let s = rng.random_range(0..self.w);
            for q in self.p.iter_mut() { q.1 = q.1.rem_euclid(self.w); if q.1 > s { q.1 -= 1; } }
            self.w -= 1;
        }
        let p = std::mem::take(&mut self.p); self.fit = 0.0;
        for q in p { self.fit += self.value(q); self.p.push(q); }
    }

    /// Pieces and images in mm
    pub fn pls(&self) -> Vec<Pl> {
        let at = |i: i32, j: i32| (i.rem_euclid(self.w) as f32 * self.m.g, self.y0 + j as f32 * self.m.g);
        let a = self.p.iter().map(|(t, i, j)| (*t, DTransformation::new(0.0, at(*i, *j))));
        a.chain(self.p.iter().map(|(t, i, j)| (*t, DTransformation::new(std::f32::consts::PI, at(-*i, self.h - *j))))).collect()
    }
}

/// A symmetric block of `k` sets that begins at density `dens` and gets shorter whenever at most the share `tol` of its cells is covered twice.
/// Returns the shortest period with that few overlaps, the pieces, the number of moves and the cells covered twice
pub fn start(inst: &Inst, maps: &Maps, k: usize, dens: f64, tol: f64, seed: u64, end: Instant, temp: (f64, f64)) -> (f32, Vec<Pl>, usize, i64) {
    let mut rng = Rng::seed_from_u64(seed);
    let types: Vec<usize> = inst.pieces.iter().enumerate().flat_map(|(i, p)| std::iter::repeat_n(i, p.qty * k / 2)).collect();
    let w = ((k as f64 * inst.set_area / inst.w / dens) as f32).max(inst.min_w);
    let mut g = Grid::new(inst, maps, w);
    g.build(types, &mut rng);
    let cells = k as f64 * inst.set_area / (maps.g as f64).powi(2);
    let (t0, mut n) = (Instant::now(), 0);
    let total = end.saturating_duration_since(t0).as_secs_f64().max(1e-6);
    let mut last: Option<(Grid, i64)> = None;
    loop {
        let s = t0.elapsed().as_secs_f64() / total;
        if s >= 1.0 { break; }
        let t = temp.0 * (temp.1 / temp.0).powf(s);
        let o = g.overlap();
        if o as f64 <= tol * cells {
            last = Some((g.clone(), o));
            // about 1.5 % while it is easy, then cell by cell
            let step = if o as f64 <= 0.25 * tol * cells { (g.w as f32 * 0.015).ceil() as i32 } else { 1 };
            if ((g.w - step) as f32) * maps.g < inst.min_w { break; }
            g.shrink(step, &mut rng);
        }
        n += g.improve(&mut rng, (Instant::now() + std::time::Duration::from_secs_f64(total / 40.0)).min(end), (t, 0.7 * t));
    }
    let o = g.overlap();
    let (g, o) = match last { Some(l) if o as f64 > tol * cells => l, _ => (g, o) };
    (g.width(), g.pls(), n, o)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::fix::tests::inst;
    use std::time::Duration;

    fn maps(t: &Inst) -> Maps { Maps::new(t, 4.0, 10.0, 4).unwrap() }

    /// The values from the bends are the same as counting cells one by one
    #[test]
    fn counted() {
        let t = inst("real100/real_000.json");
        let m = maps(&t);
        let cell = |i: usize, turned: bool, wide: bool| -> std::collections::HashSet<(i32, i32)> {
            let v: Vec<_> = t.items[i].shape_cd().vertices().iter().map(|p| if turned { (-p.0, -p.1) } else { (p.0, p.1) }).collect();
            let mut s = std::collections::HashSet::new();
            let (g, r) = (4.0f32, 10.0f32);
            for y in -200..200 { for x in -200..200 {
                let (px, py) = ((x as f32 + 0.5) * g, (y as f32 + 0.5) * g);
                let (mut o, mut d) = (false, f32::MAX);
                for k in 0..v.len() {
                    let (a, b) = (v[k], v[(k + 1) % v.len()]); let (ex, ey) = (b.0 - a.0, b.1 - a.1);
                    if (a.1 > py) != (b.1 > py) && px < ex * (py - a.1) / ey + a.0 { o = !o; }
                    let q = (((px - a.0) * ex + (py - a.1) * ey) / (ex * ex + ey * ey).max(1e-9)).clamp(0.0, 1.0);
                    d = d.min((px - a.0 - q * ex).hypot(py - a.1 - q * ey));
                }
                if o || wide && d <= r { s.insert((x, y)); }
            } }
            s
        };
        let mut rng = Rng::seed_from_u64(3);
        let mut hit = 0;
        for (a, b, o) in [(0, 1, 0), (1, 0, 1), (2, 2, 1), (3, 1, 0)] {
            let (ab, bb, aw, bw) = (cell(a, o == 1, false), cell(b, false, false), cell(a, o == 1, true), cell(b, false, true));
            let map = &m.pair[a * m.n + b][o];
            for _ in 0..60 {
                let d = (map.x0 + rng.random_range(-3..map.w as i32 + 3), map.y0 + rng.random_range(-3..(map.v.len() / map.w) as i32 + 3));
                let both = |p: &std::collections::HashSet<(i32, i32)>, q: &std::collections::HashSet<(i32, i32)>| q.iter().filter(|c| p.contains(&(c.0 + d.0, c.1 + d.1))).count() as i32;
                let (c, w) = (both(&ab, &bb), both(&aw, &bw));
                hit += (c > 0) as usize;
                // cells whose centre lies on an outline may differ by rounding
                assert!((m.over[a * m.n + b][o].at(d.0, d.1) - c).abs() <= 2 && (map.at(d.0, d.1) - (w - 4 * c)).abs() <= 12, "{a} {b} {o} {d:?}: {} {c}, {} {}", m.over[a * m.n + b][o].at(d.0, d.1), map.at(d.0, d.1), w - 4 * c);
            }
        }
        assert!(hit > 30);
    }

    /// The scan finds the best of all positions, the running total stays right, and the annealed block is a symmetric layout with a better fit and few overlaps
    #[test]
    fn search() {
        let t = inst("real100/real_000.json");
        let m = maps(&t);
        let k = 2 * ((t.min_w as f64 / (t.set_area / t.w * 1.12) / 2.0).ceil() as usize);
        let types: Vec<usize> = t.pieces.iter().enumerate().flat_map(|(i, p)| std::iter::repeat_n(i, p.qty * k / 2)).collect();
        let mut rng = Rng::seed_from_u64(1);
        let mut g = Grid::new(&t, &m, (k as f64 * t.set_area / t.w / 0.84) as f32);
        g.build(types.clone(), &mut rng);
        assert_eq!(g.p.len(), types.len());
        let total = |g: &Grid| { let mut e = Grid { p: vec![], fit: 0.0, ..g.clone() }; for q in &g.p { let f = e.value(*q); e.p.push(*q); e.fit += f; } e.fit };
        assert!((total(&g) - g.fit).abs() < 1e-3);
        let q = g.remove(3);
        let (b, f) = g.best(q.0, None, &mut vec![]);
        assert!((g.value(b) - f).abs() < 1e-3);
        for j in g.rows[q.0].0..=g.rows[q.0].1 { for i in 0..g.w { assert!(g.value((q.0, i, j)) <= f + 1e-3); } }
        let (c, _) = g.best(q.0, Some((b.1, b.2, 8)), &mut vec![]);
        assert!((c.1 - b.1).rem_euclid(g.w).min((b.1 - c.1).rem_euclid(g.w)) > 8 || (c.2 - b.2).abs() > 8);
        g.insert(q.0, None, &mut vec![]);
        let mut s = g.clone(); s.shrink(3, &mut rng);
        assert!(s.w == g.w - 3 && s.p.len() == g.p.len() && (total(&s) - s.fit).abs() < 1e-3);
        let (f0, o0) = (g.fit, g.overlap());
        let t0 = Instant::now();
        let n = g.improve(&mut rng, t0 + Duration::from_secs(2), (60.0, 3.0));
        println!("GRID k{k} {} pieces, period {:.0} mm: {n} moves in 2 s, fit {f0:.0} -> {:.0}, cells covered twice {o0} -> {} of {:.0}", 2 * g.p.len(), g.width(), g.fit, g.overlap(), k as f64 * t.set_area / 16.0);
        assert!((total(&g) - g.fit).abs() < 1e-3 && g.fit > f0 && (g.overlap() as f64) < 0.01 * k as f64 * t.set_area / 16.0);
        let b = crate::block::Block { k, w: g.width(), pls: g.pls() };
        assert!(b.pls.len() == 2 * types.len() && crate::compact::is_sym(&t, &b));
        // the cells tell the real overlap
        assert!(b.pls.iter().all(|p| crate::fix::sign(p.1.rotation() as f64).is_some()));
    }
}
