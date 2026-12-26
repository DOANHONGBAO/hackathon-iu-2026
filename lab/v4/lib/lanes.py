# Fast skeletons: the larger pieces (over 12 % of the largest) of one set are pushed one after the other against the front of the pieces already there; the other
# half of the block is the image under a half turn. Only profiles are compared, so tens of thousands of orders and turns are tried in seconds. The best few are starts for SPaDe.
import ctypes, json, os, subprocess, sys, time, numpy as np, tmpl
H, ST, GAP = 1501.98, 12.0, 1.6
def profiles(v):
    """for the turns 0, 90, 180, 270 (long side across the cloth at 0): cells high, leftmost and rightmost x per cell (x from the centroid), lowest y"""
    p = tmpl.piece(v); w = np.array(v, float) - p['c']; out = []
    for q in range(4):
        t = np.pi / 2 - p['phi'] + q * np.pi / 2; R = np.array([[np.cos(t), -np.sin(t)], [np.sin(t), np.cos(t)]]); u = w @ R.T; y0 = u[:, 1].min() - GAP / 2; n = int(np.ceil((u[:, 1].max() + GAP / 2 - y0) / ST))
        a, b = u, np.roll(u, -1, 0); L = np.full(n, 1e6); X = np.full(n, -1e6)
        for (x1, y1), (x2, y2) in zip(a, b): # an edge touches the cells between its ends (widened by half the gap)
            lo, hi = min(y1, y2) - GAP / 2, max(y1, y2) + GAP / 2; i0, i1 = max(0, int((lo - y0) // ST)), min(n - 1, int((hi - y0) // ST))
            for i in range(i0, i1 + 1):
                c = np.clip([y0 + i * ST - GAP / 2, y0 + (i + 1) * ST + GAP / 2], min(y1, y2), max(y1, y2)); xs = [x1, x2] if abs(y2 - y1) < 1e-9 else [x1 + (x2 - x1) * (z - y1) / (y2 - y1) for z in c]; L[i] = min(L[i], *xs); X[i] = max(X[i], *xs)
        out.append((n, (L - GAP / 2).astype(np.float32), (X + GAP / 2).astype(np.float32), float(y0), float(t)))
    return out
def build(PR, order, turn, tilt, lam):
    """batch of skeletons -> period, x and cell of every piece"""
    B, n = order.shape; N = int(H // ST); y = (np.arange(N) + .5) / N - .5; F = (tilt[:, None] * y[None]).astype(np.float32); Xl = np.full((B, N), 1e6, np.float32); Xr = np.full((B, N), -1e6, np.float32); px = np.zeros((B, n), np.float32); pc = np.zeros((B, n), int)
    for s in range(n):
        key = order[:, s] * 4 + turn[np.arange(B), order[:, s]]
        for k in np.unique(key):
            r = np.where(key == k)[0]; m, L, X, _, _ = PR[k // 4][k % 4]
            if m > N: px[r] = np.nan; continue
            W = np.lib.stride_tricks.sliding_window_view(F[r], m, axis=1); g = W - L; x = g.max(2); waste = (x[:, :, None] - g).sum(2) * ST; c = (waste + lam[r, None] * m * ST * x).argmin(1); a = np.arange(len(r)); xx = x[a, c]; px[r, s] = xx; pc[r, s] = c
            ix = c[:, None] + np.arange(m); Xl[r[:, None], ix] = np.minimum(Xl[r[:, None], ix], xx[:, None] + L); F[r[:, None], ix] = xx[:, None] + X; Xr[r[:, None], ix] = np.maximum(Xr[r[:, None], ix], xx[:, None] + X)
    # the front before the first piece does not count; the image under a half turn has to clear both sides, and every row its own copy one period further
    on = Xl < 9e5; both = on & on[:, ::-1]; own = np.where(on, Xr - Xl, 0).max(1); lo = np.where(both, Xl + Xl[:, ::-1], 1e9).min(1); hi = np.where(both, Xr + Xr[:, ::-1], -1e9).max(1); no = ~both.any(1); lo[no] = 0; hi[no] = 0
    w = np.maximum(hi - lo, own); w[np.isnan(px).any(1)] = 1e9; return w, px - lo[:, None] / 2, pc
def fast():
    here = os.path.dirname(os.path.abspath(__file__)); so = os.path.join(here, 'lanes.dll' if os.name == 'nt' else 'lanes.so')
    if not os.path.exists(so): subprocess.run(['gcc', '-O3', '-march=native', '-ffast-math', *([] if os.name == 'nt' else ['-fopenmp']), '-shared', '-fPIC', '-static-libgcc', '-o', so, os.path.join(here, 'lanes.c')], check=True)
    f = ctypes.CDLL(so).build; f.restype = None; return f
def pack(PR):
    M = max(q[0] for p in PR for q in p); c = np.array([q[0] for p in PR for q in p], np.int32); L = np.zeros((len(c), M), np.float32); X = L.copy()
    for i, q in enumerate(q for p in PR for q in p): L[i, :q[0]] = q[1]; X[i, :q[0]] = q[2]
    return M, c, L, X
def build_c(f, K, order, turn, tilt, lam):
    B, n = order.shape; M, c, L, X = K; w = np.zeros(B, np.float32); px = np.zeros((B, n), np.float32); pc = np.zeros((B, n), np.int64); P = lambda a: a.ctypes.data_as(ctypes.c_void_p); a = [np.ascontiguousarray(order, np.int64), np.ascontiguousarray(turn, np.int64), np.ascontiguousarray(tilt, np.float32), np.ascontiguousarray(lam, np.float32)]
    f(B, n, int(H // ST), M, ctypes.c_float(ST), P(c), P(L), P(X), *map(P, a), P(w), P(px), P(pc)); return w, px, pc
def search(path, sec=8.0, seed=0, top=8, pop=3000, thr=.12):
    I = json.load(open(path)); G = tmpl.load(path); amax = max(p['area'] for p in G['P']); rng = np.random.default_rng(seed); t = time.time()
    ids = [i for i, p in enumerate(G['P']) for _ in range(p['q']) if p['area'] >= thr * amax]; small = [i for i, p in enumerate(G['P']) for _ in range(p['q']) if p['area'] < thr * amax]; n = len(ids)
    pr = {i: profiles(I['pieces'][i]['vertices']) for i in set(ids)}; PR = [pr[i] for i in ids]; f = fast(); K = pack(PR); el = np.array([G['P'][i]['box'][0] / G['P'][i]['box'][1] for i in ids])
    order = np.argsort(rng.random((pop, n)), 1); turn = rng.integers(0, 4, (pop, n)); turn = np.where((rng.random((pop, n)) < .85) & (el > 1.3), turn & 2, turn); tilt = rng.normal(0, 120, pop); lam = rng.choice([.05, .2, .5, 1.], pop); val = None; tried = 0
    ex = lambda a, b: np.concatenate([a, b])
    while True:
        w, px, pc = build_c(f, K, order, turn, tilt, lam); tried += len(w)
        if val is not None: order, turn, tilt, lam, w, px, pc = [ex(a, b) for a, b in zip(val, (order, turn, tilt, lam, w, px, pc))]
        o = np.argsort(w); keep = []; have = {}
        for j in o: # at most 3 of (nearly) the same period, so that the population stays varied
            h = int(w[j] * 2)
            if have.get(h, 0) < 3: have[h] = have.get(h, 0) + 1; keep.append(j)
            if len(keep) == pop // 3: break
        val = [a[keep] for a in (order, turn, tilt, lam, w, px, pc)]
        if time.time() - t > sec: break
        p = rng.integers(0, len(keep), pop); order, turn, tilt, lam = [a[p].copy() for a in val[:4]]; r = np.arange(pop)
        for _ in range(2):
            i, j = rng.integers(0, n, (2, pop)); m = rng.random(pop) < .6; order[r[m], i[m]], order[r[m], j[m]] = order[r[m], j[m]], order[r[m], i[m]]; m = rng.random(pop) < .4; turn[r[m], i[m]] = (turn[r[m], i[m]] + rng.choice([1, 2, 2, 2, 3], m.sum())) % 4
        m = rng.random(pop) < .3; tilt[m] += rng.normal(0, 60, m.sum()); m = rng.random(pop) < .15; lam[m] = rng.choice([.05, .2, .5, 1.], m.sum())
    order, turn, tilt, lam, w, px, pc = val; out = []; sig = []; wt = 2 * G['area'] / H / .78
    for j in range(len(w)):
        s = {(ids[order[j, z]], turn[j, order[j, z]], int(pc[j, z] * ST // 100), int(px[j, z] // 100)) for z in range(n)}
        if any(len(s & q) > .7 * len(s) for q in sig): continue
        sig.append(s); W2 = max(wt, float(w[j])); sx = W2 / float(w[j]); pl = []
        for z in range(n):
            e = order[j, z]; m, L, X, y0, t = PR[e][turn[j, e]]; pl.append((int(ids[e]), float(t), float((px[j, z] * sx) % W2), float(pc[j, z] * ST - y0)))
        pl += [(int(i), float(rng.random() * 6.28), float(rng.random() * W2), float(rng.random() * H)) for i in small]; out.append(dict(k=2, w=W2, pls=pl, own=float(w[j]), big=n))
        if len(out) == top: break
    return out, dict(tried=tried, n=n, best=float(w[0]), fill=round(2 * sum(G['P'][i]['area'] for i in ids) / H / float(w[0]), 3), target=2 * G['area'] / H / .89, large=sum(G['P'][i]['area'] for i in ids) / G['area'])
if __name__ == '__main__':
    out, s = search(sys.argv[1], float(sys.argv[2])); print(s, [round(o['own']) for o in out])
    from shapely.geometry import Polygon; from shapely import affinity
    I = json.load(open(sys.argv[1])); G = tmpl.load(sys.argv[1])
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    f, ax = plt.subplots(1, 4, figsize=(18, 6))
    for a, o in zip(ax, out):
        w, sx = o['own'], o['own'] / o['w']; P = []
        for i, t, x, y in o['pls'][:o['big']]:
            c = (np.array(I['pieces'][i]['vertices'], float) - G['P'][i]['c']) @ np.array([[np.cos(t), np.sin(t)], [-np.sin(t), np.cos(t)]])
            for g in (c + [x * sx, y], -c + [w - x * sx, H - y]): P.append(Polygon(g).buffer(0))
        A = sum(p.intersection(affinity.translate(q, z, 0)).area for i, p in enumerate(P) for j, q in enumerate(P) for z in (-w, 0, w) if j > i or (j == i and z > 0)); out_ = sum(p.area - p.intersection(Polygon([(-9e3, 0), (9e3, 0), (9e3, H), (-9e3, H)])).area for p in P)
        print('period %.0f' % w, 'large pieces fill %.3f' % (sum(p.area for p in P) / w / H), 'overlap %.5f' % (A / w / H), 'outside %.1f' % out_)
        for p in P:
            for z in (-w, 0, w): a.fill(*np.array(affinity.translate(p, z, 0).exterior.coords).T, alpha=.5, ec='k', lw=.5)
        a.set_xlim(0, w); a.set_ylim(0, H); a.set_aspect('equal')
    f.savefig('lanes.png', dpi=60)
