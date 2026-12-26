# skeletons of the larger pieces by annealing (skel.c)
from concurrent.futures import ThreadPoolExecutor
import ctypes, json, os, subprocess, sys, time, numpy as np, tmpl
H, ST, GAP = 1501.98, 3.0, 1.2; N = int(H // ST)
def lib():
    here = os.path.dirname(os.path.abspath(__file__)); so = os.path.join(here, 'skel.dll' if os.name == 'nt' else 'skel.so')
    if not os.path.exists(so): subprocess.run(['gcc', '-O3', '-march=native', '-ffast-math', '-shared', '-fPIC', '-static-libgcc', '-o', so, os.path.join(here, 'skel.c')], check=True)
    f = ctypes.CDLL(so); f.anneal.restype = ctypes.c_longlong; return f
P = lambda a: a.ctypes.data_as(ctypes.c_void_p)
def turned(I, G, i, q, a=0.):
    p = G['P'][i]; t = np.pi / 2 - p['phi'] + q * np.pi / 2 + a; return (np.array(I['pieces'][i]['vertices'], float) - p['c']) @ np.array([[np.cos(t), np.sin(t)], [-np.sin(t), np.cos(t)]]), float(t)
def lines(u):
    """leftmost and rightmost x on lines ST apart, centred on the piece; it owns round(height + gap) lines, so stacks that fit exactly are kept"""
    y0 = u[:, 1].min(); h = u[:, 1].max() - y0; m = max(1, int(round((h + GAP) / ST))); ys = y0 + h / 2 + (np.arange(m) - (m - 1) / 2) * ST; L = np.full(m, np.inf); X = np.full(m, -np.inf)
    for (x1, y1), (x2, y2) in zip(u, np.roll(u, -1, 0)):
        if y1 == y2: continue
        r = slice(*np.searchsorted(ys, [min(y1, y2), max(y1, y2)])); z = x1 + (x2 - x1) * (ys[r] - y1) / (y2 - y1); L[r] = np.minimum(L[r], z); X[r] = np.maximum(X[r], z)
    b = ~np.isfinite(L); L[b] = 1e8; X[b] = -1e8; return m, L, X, float(ys[0] - ST / 2 + GAP / 2)
def search(path, sec=5., seed=0, chains=8, thr=.12, steps=None, k=2, tilts=(0.,), par=1):
    """`par` threads with `chains` chains each"""
    f = lib(); I = json.load(open(path)); G = tmpl.load(path); am = max(p['area'] for p in G['P']); T = [i for i, p in enumerate(G['P']) if p['area'] >= thr * am]; t = time.time()
    TL = len(tilts); R = [turned(I, G, i, q, np.radians(a)) for i in T for a in tilts for q in range(4)]; A = [lines(u) for u, _ in R]; V = len(A); m = np.array([a[0] for a in A], np.int32); M = int(m.max()); L = np.full((V, M), 1e8, np.float32); X = np.full((V, M), -1e8, np.float32)
    for v, a in enumerate(A): L[v, :a[0]] = a[1]; X[v, :a[0]] = a[2]
    tab = np.zeros((V, V, 2 * M - 1), np.float32); f.table(V, M, P(m), P(L), P(X), ctypes.c_float(GAP), P(tab))
    typ = np.array([z for z, i in enumerate(T) for _ in range(G['P'][i]['q'] * k // 2)], np.int32); n = len(typ); alt = np.ones(n, np.int32); t1 = time.time() - t
    def go(steps, seed):
        w = np.zeros(chains, np.float32); a = [np.zeros((chains, n), np.int32) for _ in range(3)]; x = np.zeros((chains, 2 * n), np.float32)
        f.anneal(chains, ctypes.c_longlong(steps), n, N, V, M, P(m), P(tab), P(typ), P(alt), TL, ctypes.c_float(.01), ctypes.c_float(.0005), ctypes.c_uint64(seed), P(w), *map(P, a), P(x)); return w, *a, x
    with ThreadPoolExecutor(par) as pool:
        many = lambda steps, seed: [np.concatenate(z) for z in zip(*pool.map(lambda j: go(steps, 1000 * seed + j), range(par)))]
        if steps is None: s = time.time(); many(2000, 99); steps = int(2000 * max(.2, sec - (time.time() - t)) / (time.time() - s))
        w, var, y, o, x = many(steps, seed)
    return dict(A=A, TL=TL, w=w, var=var, y=y, ord=o, x=x, typ=typ, T=T, turn=[r[1] for r in R], y0=[a[3] for a in A], n=n, steps=steps, table=t1, area=G['area'], big=sum(G['P'][T[z]]['area'] for z in typ))
def starts(path, sec=20., seed=0, chains=16, top=8, thr=.12, dens=.78, k=2, tilts=(0.,), par=1):
    """best skeletons of different chains as rough starts: exact symmetric period by a linear programme, small pieces anywhere"""
    from scipy.optimize import linprog
    G = tmpl.load(path); s = search(path, sec, seed, chains, thr, k=k, tilts=tilts, par=par); n = s['n']; rng = np.random.default_rng(seed); out = []; wt = k * G['area'] / H / dens; small = [i for i, p in enumerate(G['P']) if i not in s['T'] for _ in range(p['q'] * k // 2)]
    A = s['A']; sig = []
    for c in np.argsort(s['w']):
        if len(out) == top: break
        q = [s['var'][c][e] for e in s['ord'][c]]; h = [s['y'][c][e] for e in s['ord'][c]]; q += [v ^ 2 for v in q[::-1]]; h += [N - A[v][0] - z for v, z in zip(q[n:], h[::-1])]; g = {(v, z // 12) for v, z in zip(q, h)}
        if any(len(g & o) > .8 * len(g) for o in sig): continue
        sig.append(g); K = 2 * n; B = []; b = [] # x of an image = C - x of its piece; unknowns x[0..n), C, w
        F = np.full((K, N), -np.inf); E = np.full((K, N), np.inf)
        for z in range(K): F[z, h[z]:h[z] + A[q[z]][0]] = A[q[z]][2]; E[z, h[z]:h[z] + A[q[z]][0]] = A[q[z]][1]
        F[F < -1e7] = -np.inf; E[E > 1e7] = np.inf
        for t in range(K):
            d = (F[t] - E).max(1) + GAP
            for z in np.where(d > -1e8)[0]:
                r = np.zeros(n + 2); r[t if t < n else K - 1 - t] += 1 if t < n else -1; r[n] += t >= n; r[z if z < n else K - 1 - z] -= 1 if z < n else -1; r[n] -= z >= n; r[n + 1] -= z <= t; B.append(r); b.append(-d[z])
        r = linprog(np.r_[np.zeros(n + 1), 1], A_ub=np.array(B), b_ub=b, bounds=[(None, None)] * (n + 1) + [(1, None)])
        if not r.success: continue
        w = r.x[-1]; W2 = max(wt, w); sx = W2 / w; x = (r.x[:n] - r.x[n] / 2); pl = [(int(s['T'][q[z] // 4 // s['TL']]), s['turn'][q[z]], float((x[z] * sx) % W2), float(h[z] * ST - s['y0'][q[z]] + GAP / 2)) for z in range(n)]
        out.append(dict(k=k, w=float(W2), pls=pl + [(int(i), float(rng.random() * 6.28), float(rng.random() * W2), float(rng.random() * H)) for i in small], own=float(w), chain=float(s['w'][c]), big=n))
    return out, dict(n=n, steps=s['steps'], big=float(s['big'] / s['area']), dens=[round(100 * k * G['area'] / 1500 / o['own'], 2) for o in out])
if __name__ == '__main__':
    from shapely.geometry import Polygon; from shapely import affinity
    path = sys.argv[1]; t = time.time(); O, z = starts(path, float(sys.argv[2]), chains=int(sys.argv[3]), top=4); print(z, '%.1f s' % (time.time() - t)); I = json.load(open(path)); G = tmpl.load(path)
    import matplotlib; matplotlib.use('Agg'); import matplotlib.pyplot as plt
    f, ax = plt.subplots(1, 4, figsize=(18, 6))
    for a, o in zip(ax, O):
        w, sx = o['own'], o['own'] / o['w']; Z = []
        for i, t, x, y in o['pls'][:o['big']]:
            c = (np.array(I['pieces'][i]['vertices'], float) - G['P'][i]['c']) @ np.array([[np.cos(t), np.sin(t)], [-np.sin(t), np.cos(t)]])
            for g in (c + [x * sx, y], -c + [w - x * sx, H - y]): Z.append(Polygon(g).buffer(0))
        S = sum(p.intersection(affinity.translate(q, d, 0)).area for i, p in enumerate(Z) for j, q in enumerate(Z) for d in (-w, 0, w) if j > i or (j == i and d > 0)); print('period %.1f (chain %.1f) fill %.3f overlap %.5f outside %.2f' % (w, o['chain'], sum(p.area for p in Z) / w / H, S / w / H, max(0, -min(p.bounds[1] for p in Z), max(p.bounds[3] for p in Z) - H)))
        for p in Z:
            for d in (-w, 0, w): a.fill(*np.array(affinity.translate(p, d, 0).exterior.coords).T, alpha=.5, ec='k', lw=.5)
        a.set_xlim(0, w); a.set_ylim(0, H); a.set_aspect('equal')
    f.savefig('skel.png', dpi=60)
