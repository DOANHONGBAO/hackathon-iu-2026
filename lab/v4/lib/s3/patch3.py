s=open('again.py',encoding='utf-8').read()
a="if __name__ == '__main__':"; assert s.count(a)==1
s=s.replace(a,'''def to_lib(path, s, k, dens=.78, top=4, seed=0):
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
'''+a)
open('again.py','w',encoding='utf-8').write(s)
