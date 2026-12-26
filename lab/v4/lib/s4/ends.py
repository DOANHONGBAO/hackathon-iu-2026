# can the large pieces of the two fabric ends lie shorter? finished 5-minute sheets, the pattern in the middle stays where it is
import ctypes, json, os, subprocess, sys, time, numpy as np; sys.path[:0] = ['.', '../s3']; import tmpl
from again import sides, rot
HS, ST, GAP = 1500.0, 2.5, 1.0; N = int((HS + GAP) // ST); P = lambda a: a.ctypes.data_as(ctypes.c_void_p); F = ctypes.c_float
if not os.path.exists('ends.dll') or os.path.getmtime('ends.dll') < os.path.getmtime('ends.c'): subprocess.run(['gcc', '-O3', '-march=native', '-ffast-math', '-shared', '-static-libgcc', '-o', 'ends.dll', 'ends.c'], check=True)
f = ctypes.CDLL('./ends.dll'); f.length.restype = F
def lines(u):
    y0 = u[:, 1].min(); h = u[:, 1].max() - y0; m = max(1, int(round((h + GAP) / ST))); ys = y0 + h / 2 + (np.arange(m) - (m - 1) / 2) * ST; L, X = sides(u, ys); b = ~np.isfinite(L); L[b] = 1e8; X[b] = -1e8; return m, L, X, float(ys[0] - ST / 2)
def one(name, sheet, zone, sec, chains=4, TL=5, thr=.12, seed=1, side=0):
    D = '../../../../data/extracted/ITHackathon-main/train/set_%s.json' % name; I = json.load(open(D)); G = tmpl.load(D); idx = {p['id']: i for i, p in enumerate(I['pieces'])}; am = max(p['area'] for p in G['P']); E = []; prof = np.full(N, 1e7, np.float32); yl = (np.arange(N) + .5) * ST - GAP / 2; t = time.time(); As = 0
    for p in json.load(open(sheet))['placements']:
        i = idx[p['piece_id']]; v = np.array(p['vertices'], float); v = [6000., HS] - v if side else v; c0 = np.array(I['pieces'][i]['vertices'], float) - G['P'][i]['c']; c = v.mean(0) - 0; a = c0 - c0.mean(0); b = v - v.mean(0); ang = float(np.arctan2((a[:, 0] * b[:, 1] - a[:, 1] * b[:, 0]).sum(), (a * b).sum())); o = v.mean(0) - c0.mean(0) @ rot(ang)
        if o[0] < zone:
            if G['P'][i]['area'] >= thr * am: E.append((i, ang, o[0], o[1]))
            else: As += G['P'][i]['area']
        elif v[:, 0].min() < zone + 1500: l, _ = sides(v, yl); prof = np.minimum(prof, np.where(np.isfinite(l), l, 1e7)).astype(np.float32)
    n = len(E); T = sorted({e[0] for e in E}); C = {i: np.array(I['pieces'][i]['vertices'], float) - G['P'][i]['c'] for i in T}
    def qa(i, a): v = a - np.pi / 2 + G['P'][i]['phi']; return int(np.round(v / (np.pi / 2))) % 4, (v + np.pi / 4) % (np.pi / 2) - np.pi / 4
    tl = {}
    for i in T:
        u = []
        for z in sorted(qa(i, a)[1] for j, a, _, _ in E if j == i):
            if not u or z - u[-1] > .003: u.append(z)
        for d in (0., .06, -.06, .12, -.12, .03, -.03):
            if len(u) < TL and min(abs(d - z) for z in u) > .012: u.append(d)
        tl[i] = sorted(u)
    TL = max(map(len, tl.values()))
    for i in T:
        while len(tl[i]) < TL: tl[i].append(tl[i][-1] + .03)
    ang = lambda i, h, q: np.pi / 2 - G['P'][i]['phi'] + q * np.pi / 2 + tl[i][h]; Z = [lines(C[i] @ rot(ang(i, h, q))) for i in T for h in range(TL) for q in range(4)]; V = len(Z); m = np.array([a[0] for a in Z], np.int32); M = int(m.max()); L = np.full((V, M), 1e8, np.float32); X = np.full((V, M), -1e8, np.float32)
    for v, a in enumerate(Z): L[v, :a[0]] = a[1]; X[v, :a[0]] = a[2]
    tab = np.zeros((V, V, 2 * M - 1), np.float32); f.table(V, M, P(m), P(L), P(X), F(GAP), P(tab)); wall = np.array([-(C[i] @ rot(ang(i, h, q)))[:, 0].min() for i in T for h in range(TL) for q in range(4)], np.float32); right = np.zeros((V, N), np.float32); f.profile(V, M, N, P(m), P(X), P(prof), F(GAP), P(right)); tt = time.time() - t
    typ = np.array([T.index(e[0]) for e in E], np.int32); st = np.zeros(3 * n, np.int32); order = sorted(range(n), key=lambda e: E[e][2])
    for e, (i, a, x, y) in enumerate(E): q, d = qa(i, a); h = int(np.argmin([abs(d - g) for g in tl[i]])); v = (typ[e] * TL + h) * 4 + q; st[e] = v; st[n + e] = np.clip(round((y + Z[v][3] + GAP / 2) / ST), 0, N - m[v])
    # left-to-right order that agrees with the layout: repeatedly take a piece with nothing on its left among the rest
    S = [sides(C[i] @ rot(a) + [x, y], yl) for i, a, x, y in E]; rest = list(order); od = []
    while rest:
        for e in rest:
            if all(e == z or not (o := np.isfinite(S[e][0]) & np.isfinite(S[z][0])).any() or np.median(S[z][0][o] + S[z][1][o] - S[e][0][o] - S[e][1][o]) > 0 for z in rest): break
        else: e = rest[0]
        od.append(e); rest.remove(e)
    st[2 * n:] = od; now = f.length(n, N, V, M, P(tab), P(wall), P(right), P(st), P(st[n:].copy()), P(st[2 * n:].copy()), None); res = {}
    for kind, init, t0, t1 in (('near', st, 6., .5), ('fresh', None, 60., .7)):
        w = np.zeros(chains, np.float32); b = np.zeros((chains, 3 * n), np.int32); z = time.time(); f.anneal(1, ctypes.c_longlong(20000), n, N, V, M, P(m), P(tab), P(wall), P(right), P(typ), TL, F(t0), F(t1), ctypes.c_uint64(5), P(init) if init is not None else None, P(w), P(b)); steps = int(20000 * sec / chains / (time.time() - z + 1e-6))
        f.anneal(chains, ctypes.c_longlong(steps), n, N, V, M, P(m), P(tab), P(wall), P(right), P(typ), TL, F(t0), F(t1), ctypes.c_uint64(seed), P(init) if init is not None else None, P(w), P(b)); res[kind] = np.sort(w).round(1).tolist()
    room = (prof.clip(0, 6000).sum() * ST - sum(G['P'][e[0]]['area'] for e in E)); return dict(file=name, side=side, n=n, steps=steps, table=round(tt, 1), now=round(now, 1), small=round(As / 1500, 1), room=round(room / 1500, 1), **res)
if __name__ == '__main__':
    for a in sys.argv[3:]:
        for side in (0, 1): print(one(a, '../../t8all_1/%s.json' % a, float(sys.argv[1]), float(sys.argv[2]), side=side), flush=True)
