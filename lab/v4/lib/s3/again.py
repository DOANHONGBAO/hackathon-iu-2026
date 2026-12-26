# improve the skeleton of a block that SPaDe has already pressed: same turns (plus a few tilts around), order / place / half-turn moves at low temperature
from concurrent.futures import ThreadPoolExecutor
import ctypes, json, os, subprocess, sys, time, numpy as np; sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); import tmpl
from scipy.optimize import linprog
H, ST, GAP = 1501.98, 4.0, 1.2; N = int(H // ST); P = lambda a: a.ctypes.data_as(ctypes.c_void_p)
def lib():
    here = os.path.dirname(os.path.abspath(__file__)); so = os.path.join(here, 'skel.dll' if os.name == 'nt' else 'skel.so')
    if not os.path.exists(so): subprocess.run(['gcc', '-O3', '-march=native', '-ffast-math', '-shared', '-fPIC', '-static-libgcc', '-o', so, os.path.join(here, 'skel.c')], check=True)
    f = ctypes.CDLL(so); f.anneal.restype = ctypes.c_longlong; f.lap.restype = ctypes.c_float; return f
rot = lambda t: np.array([[np.cos(t), np.sin(t)], [-np.sin(t), np.cos(t)]])
def sides(u, ys):
    L = np.full(len(ys), np.inf); X = np.full(len(ys), -np.inf)
    for (x1, y1), (x2, y2) in zip(u, np.roll(u, -1, 0)):
        if y1 == y2: continue
        r = slice(*np.searchsorted(ys, [min(y1, y2), max(y1, y2)])); z = x1 + (x2 - x1) * (ys[r] - y1) / (y2 - y1); L[r] = np.minimum(L[r], z); X[r] = np.maximum(X[r], z)
    return L, X
def lines(u):
    """as in skel.py, but the height is rounded to the nearest line: stacks that fit exactly are kept, SPaDe removes the millimetre of overlap"""
    y0 = u[:, 1].min(); h = u[:, 1].max() - y0; m = max(1, int(round((h + GAP) / ST))); ys = y0 + h / 2 + (np.arange(m) - (m - 1) / 2) * ST; L, X = sides(u, ys)
    b = ~np.isfinite(L); L[b] = 1e8; X[b] = -1e8; return m, L, X, float(ys[0] - ST / 2)
def pairs(F, w0):
    """a saved block lists every piece; keep one of each pair that a half turn maps onto each other"""
    F = list(F); out = []
    while F:
        i, a, x, y = F.pop(0); best = min(((abs((w0 - x - u + w0 / 2) % w0 - w0 / 2) + abs(H - y - v), z) for z, (j, _, u, v) in enumerate(F) if j == i), default=(1e9, 0))
        if best[0] > 3: return None
        F.pop(best[1]); out.append((i, a, x, y))
    return out
def cut(E, S, w0):
    """positions on the cylinder that respect every left/right relation and the half turn (piece s and its image s + n), as near as possible to the centres"""
    K = len(E); n = K // 2; cx = np.array([e[2] for e in E]); A = []; b = []; Ae = []; be = []
    for s in range(K):
        for z in range(K):
            o = np.isfinite(S[s][0]) & np.isfinite(S[z][0])
            if s == z or not o.any(): continue
            g = int(np.floor(np.median(S[z][0][o] + S[z][1][o] - S[s][0][o] - S[s][1][o]) / 2 / w0)); r = np.zeros(2 * K); r[s] += 1; r[z] -= 1; A.append(r); b.append(-g * w0 - 1.) # copy z - g*w0 is the first one to the right of s
    for s in range(K):
        for sg in (1, -1): r = np.zeros(2 * K); r[s] = sg; r[K + s] = -1; A.append(r); b.append(sg * cx[s])
    for s in range(n): r = np.zeros(2 * K); r[s] = r[s + n] = 1; Ae.append(r); be.append(round((cx[s] + cx[s + n]) / w0) * w0)
    r = linprog(np.r_[np.zeros(K), np.ones(K)], A_ub=np.array(A), b_ub=b, A_eq=np.array(Ae), b_eq=be, bounds=[(None, None)] * K + [(0, None)] * K)
    return r.x[:K] % w0 if r.success else None
def improve(path, bl, sec=5., seed=0, chains=4, par=1, thr=.12, TL=7, t0=.002, t1=.0002, steps=None):
    f = lib(); I = json.load(open(path)); G = tmpl.load(path); am = max(p['area'] for p in G['P']); T = [i for i, p in enumerate(G['P']) if p['area'] >= thr * am]; w0 = bl['w']; t = time.time(); C = {i: np.array(I['pieces'][i]['vertices'], float) - G['P'][i]['c'] for i in T}
    Q = pairs([(i, a, x % w0, y) for i, a, x, y in bl['pls'] if i in C], w0)
    if Q is None: return 'not half-turn symmetric'
    n = len(Q); E = Q + [(i, a + np.pi, (w0 - x) % w0, H - y) for i, a, x, y in Q]; ys = np.arange(1., H, ST); p = cut(E, [sides(C[i] @ rot(a) + [x, y], ys) for i, a, x, y in E], w0)
    if p is None: return 'no order'
    half = np.argsort(p)[:n]
    if len({z % n for z in half}) < n: return 'a piece and its image on one side of the cut'
    def qa(i, a): v = a - np.pi / 2 + G['P'][i]['phi']; return int(np.round(v / (np.pi / 2))) % 4, (v + np.pi / 4) % (np.pi / 2) - np.pi / 4
    tl = {} # tilts: those of the block for each type, filled up with others
    for i in T:
        u = []
        for z in sorted({round(qa(i, a)[1], 5) for j, a, _, _ in E if j == i}):
            if not u or z - u[-1] > .004: u.append(z)
        for d in (0., .05, -.05, .1, -.1, .025, -.025, .15, -.15, .2, -.2):
            if len(u) < TL and min(abs(d - z) for z in u) > .012: u.append(d)
        tl[i] = sorted(u)
    TL = max(map(len, tl.values()))
    for i in T:
        while len(tl[i]) < TL: tl[i].append(tl[i][-1] + .03)
    ang = lambda i, h, q: np.pi / 2 - G['P'][i]['phi'] + q * np.pi / 2 + tl[i][h]; Z = [lines(C[i] @ rot(ang(i, h, q))) for i in T for h in range(TL) for q in range(4)]; V = len(Z); m = np.array([a[0] for a in Z], np.int32); M = int(m.max()); L = np.full((V, M), 1e8, np.float32); X = np.full((V, M), -1e8, np.float32)
    for v, a in enumerate(Z): L[v, :a[0]] = a[1]; X[v, :a[0]] = a[2]
    tab = np.zeros((V, V, 2 * M - 1), np.float32); f.table(V, M, P(m), P(L), P(X), ctypes.c_float(GAP), P(tab)); tt = time.time() - t
    typ = np.array([T.index(E[z][0]) for z in half], np.int32); srt = np.argsort(typ, kind='stable'); half = half[srt]; typ = typ[srt]; rank = np.argsort(np.argsort(p[half])); st = np.zeros(3 * n, np.int32)
    for e, z in enumerate(half):
        i, a, x, y = E[z]; q, d = qa(i, a); h = int(np.argmin([abs(d - g) for g in tl[i]])); v = (typ[e] * TL + h) * 4 + q; st[e] = v; st[n + e] = np.clip(round((y + Z[v][3]) / ST), 0, N - m[v]); st[2 * n + rank[e]] = e
    x0 = np.zeros(2 * n, np.float32); start = f.lap(n, N, V, M, P(m), P(tab), P(st), P(x0)); alt = np.ones(n, np.int32)
    def go(steps, seed):
        w = np.zeros(chains, np.float32); a = [np.zeros((chains, n), np.int32) for _ in range(3)]; x = np.zeros((chains, 2 * n), np.float32)
        f.anneal(chains, ctypes.c_longlong(steps), n, N, V, M, P(m), P(tab), P(typ), P(alt), TL, ctypes.c_float(t0), ctypes.c_float(t1), ctypes.c_uint64(seed), P(st), P(w), *map(P, a), P(x)); return w, *a, x
    with ThreadPoolExecutor(par) as pool:
        many = lambda steps, seed: [np.concatenate(z) for z in zip(*pool.map(lambda j: go(steps, 1000 * seed + j), range(par)))]
        if steps is None: s = time.time(); many(1000, 99); steps = int(1000 * max(.2, sec - (time.time() - t)) / (time.time() - s))
        w, var, y, od, x = many(steps, seed)
    return dict(w0=w0, start=start, w=w, var=var, y=y, ord=od, x=x, typ=typ, T=T, TL=TL, n=n, steps=steps, table=tt, Z=Z, ang=ang, st=st)
def to_lib(path, s, k, dens=.78, top=4, seed=0):
    """rough starts for SPaDe from improved skeletons: exact symmetric period by a linear programme, small pieces anywhere"""
    G = tmpl.load(path); rng = np.random.default_rng(seed); n = s['n']; K = 2 * n; Z = s['Z']; TL = s['TL']; wt = k * G['area'] / H / dens; small = [i for i in range(len(G['P'])) if i not in s['T'] for _ in range(G['P'][i]['q'] * k // 2)]; out = []; sig = []
    for c in np.argsort(s['w']):
        if len(out) == top: break
        q = [s['var'][c][e] for e in s['ord'][c]]; h = [s['y'][c][e] for e in s['ord'][c]]; q += [v ^ 2 for v in q[::-1]]; h += [N - Z[v][0] - z for v, z in zip(q[n:], h[::-1])]; g = {(v, z // 12) for v, z in zip(q, h)}
        if any(len(g & o) > .8 * len(g) for o in sig): continue
        sig.append(g); F = np.full((K, N), -np.inf); E = np.full((K, N), np.inf); B = []; b = []
        for z in range(K): F[z, h[z]:h[z] + Z[q[z]][0]] = Z[q[z]][2]; E[z, h[z]:h[z] + Z[q[z]][0]] = Z[q[z]][1]
        F[F < -1e7] = -np.inf; E[E > 1e7] = np.inf
        for t in range(K):
            d = (F[t] - E).max(1) + GAP
            for z in np.where(d > -1e8)[0]:
                r = np.zeros(n + 2); r[t if t < n else K - 1 - t] += 1 if t < n else -1; r[n] += t >= n; r[z if z < n else K - 1 - z] -= 1 if z < n else -1; r[n] -= z >= n; r[n + 1] -= z <= t; B.append(r); b.append(-d[z])
        r = linprog(np.r_[np.zeros(n + 1), 1], A_ub=np.array(B), b_ub=b, bounds=[(None, None)] * (n + 1) + [(1, None)])
        if not r.success: continue
        w = r.x[-1]; W2 = max(wt, w); x = r.x[:n] - r.x[n] / 2
        pl = [(int(s['T'][q[z] // 4 // TL]), float(s['ang'](s['T'][q[z] // 4 // TL], q[z] // 4 % TL, q[z] % 4)), float((x[z] * W2 / w) % W2), float(h[z] * ST - Z[q[z]][3])) for z in range(n)]
        out.append(dict(k=k, w=float(W2), pls=pl + [(int(i), float(rng.random() * 6.28), float(rng.random() * W2), float(rng.random() * H)) for i in small], own=float(w)))
    return out
if __name__ == '__main__':
    D = '../../../../data/extracted/ITHackathon-main/train/set_%s.json'; seen = {}
    for l in open('../../thr_skel.jsonl'):
        r = json.loads(l); b = r['best'][0]
        if b['k'] == 2 and (r['file'] not in seen or b['w'] < seen[r['file']]['w']): seen[r['file']] = b
    for g, b in seen.items():
        if len(sys.argv) > 2 and g not in sys.argv[2:]: continue
        t = time.time(); s = improve(D % g, b, float(sys.argv[1]))
        print(g, s if isinstance(s, str) else 'n %d turns %d steps %d table %.1f | block %.1f, its large pieces on lines %.1f, improved %s (%.1f s)' % (s['n'], s['TL'], s['steps'], s['table'], s['w0'], s['start'], np.sort(s['w']).round(1).tolist(), time.time() - t), flush=True)
