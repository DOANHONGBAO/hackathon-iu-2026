"""Second checker, without shapely: works directly on the written coordinates.
Whole sets, rigid copies (turned, never flipped), inside the sheet, at least 1 mm between any two pieces.
usage: validate2.py INPUT OUTPUT [INPUT OUTPUT ...]"""
import json, math, sys, collections
import numpy as np
TOL = 1e-6

def area(v): x, y = v[:, 0], v[:, 1]; return .5 * float(np.sum(x * np.roll(y, -1) - y * np.roll(x, -1)))
def cr(a, b): return a[..., 0] * b[..., 1] - a[..., 1] * b[..., 0]
def inside(p, v):
    a, b = v, np.roll(v, -1, 0); c = (a[:, 1] > p[1]) != (b[:, 1] > p[1])
    return bool(np.sum(p[0] < (b[c, 0] - a[c, 0]) * (p[1] - a[c, 1]) / (b[c, 1] - a[c, 1]) + a[c, 0]) % 2)
def pts_seg(P, A, B):
    d = B - A; q = P[:, None] - A[None]; t = np.clip((q * d).sum(-1) / np.maximum((d * d).sum(-1), 1e-30), 0, 1)
    return float(np.sqrt(((q - t[..., None] * d) ** 2).sum(-1)).min())
def dist(U, V):
    A, B, C, D = U, np.roll(U, -1, 0), V, np.roll(V, -1, 0)
    ab, cd = (B - A)[:, None], (D - C)[None]; ac = C[None] - A[:, None]
    s1, s2 = cr(ab, ac), cr(ab, D[None] - A[:, None]); s3, s4 = cr(cd, -ac), cr(cd, B[:, None] - C[None])
    if ((s1 * s2 < 0) & (s3 * s4 < 0)).any() or inside(U[0], V) or inside(V[0], U): return 0.0
    return min(pts_seg(U, C, D), pts_seg(V, A, B))

def check(I, O):
    L, W = I.get('L', 6000), I.get('W', 1500); T = {p['id']: p for p in I['pieces']}; err = []
    want = {i: p['quantity'] for i, p in T.items()}; got = collections.defaultdict(collections.Counter); G = []; dev = 0.0
    for k, p in enumerate(O['placements']):
        t = T[p['piece_id']]; got[p['set_id']][p['piece_id']] += 1
        if 'radius' in t: raise SystemExit('circles are not handled here')
        a, b = np.array(t['vertices'], float), np.array(p['vertices'], float)
        if a.shape != b.shape: err.append(f'{k}: vertex count'); continue
        # every distance between two vertices is kept, and the turning direction as well
        da = np.hypot(*(a[:, None] - a[None]).transpose(2, 0, 1)); db = np.hypot(*(b[:, None] - b[None]).transpose(2, 0, 1)); e = float(np.abs(da - db).max()); dev = max(dev, e)
        if e > 1e-4: err.append(f'{k}: shape changed by {e:.2e}')
        if area(a) * area(b) <= 0: err.append(f'{k}: flipped')
        if b[:, 0].min() < -TOL or b[:, 1].min() < -TOL or b[:, 0].max() > L + TOL or b[:, 1].max() > W + TOL: err.append(f'{k}: outside the sheet')
        G.append(b)
    for s, c in got.items():
        if dict(c) != want: err.append(f'set {s} incomplete')
    lo = np.array([g.min(0) for g in G]) - 1.01; hi = np.array([g.max(0) for g in G]); gap = math.inf
    for i in range(len(G)):
        for j in np.nonzero((lo[i] <= hi[i + 1:]).all(1) & (lo[i + 1:] <= hi[i]).all(1))[0] + i + 1:
            d = dist(G[i], G[j]); gap = min(gap, d)
            if d < 1 - TOL: err.append(f'{i} and {j} only {d:.6f} mm apart')
    A = sum(abs(area(np.array(p['vertices'], float))) * p['quantity'] for p in I['pieces'])
    return dict(valid=not err, sets=len(got), pieces=len(G), score=100 * len(got) * A / (L * W), gap=gap, dev=dev, errors=err[:4])

if __name__ == '__main__':
    for a, b in zip(sys.argv[1::2], sys.argv[2::2]): print(b, json.dumps(check(json.load(open(a, encoding='utf-8')), json.load(open(b, encoding='utf-8')))), flush=True)
