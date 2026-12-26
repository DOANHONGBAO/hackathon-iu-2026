# Templates behind the pieces, and layouts carried over from a solved file to a new one.
import json, numpy as np
from scipy.optimize import linear_sum_assignment
from shapely.geometry import Polygon
NX, NY = 60, 24
_X, _Y = np.meshgrid((np.arange(NX) + .5) / NX, (np.arange(NY) + .5) / NY); Q = np.c_[_X.ravel(), _Y.ravel()]
def inside(v, q):
    x, y = q[:, 0], q[:, 1]; r = np.zeros(len(q), bool); a = v; b = np.roll(v, -1, 0)
    for (x1, y1), (x2, y2) in zip(a, b):
        if y1 != y2: r ^= ((y1 > y) != (y2 > y)) & (x < (x2 - x1) * (y - y1) / (y2 - y1) + x1)
    return r
def piece(v):
    """centroid, area, angle of the long side of the smallest box, box size, outline as a picture stretched to the box"""
    g = Polygon(v); c = np.array(g.centroid.coords[0]); m = np.array(g.minimum_rotated_rectangle.exterior.coords)[:4]
    e = [np.linalg.norm(m[1] - m[0]), np.linalg.norm(m[2] - m[1])]; i = int(np.argmax(e)); u = (m[i + 1] - m[i]) / e[i]; n = np.array([-u[1], u[0]])
    w = (np.array(v) - c) @ np.c_[u, n]; lo = w.min(0); s = np.maximum(w.max(0) - lo, 1e-6)
    return dict(c=c, area=g.area, phi=float(np.arctan2(u[1], u[0])), box=s, lo=lo, pic=inside((w - lo) / s, Q).reshape(NY, NX))
def load(path):
    I = json.load(open(path)); P = [dict(piece(np.array(p['vertices'], float)), q=p['quantity']) for p in I['pieces']]
    return dict(P=P, area=sum(p['q'] * p['area'] for p in P))
# pictures of a piece turned by 180 degrees, mirrored (y), and both
def views(k): return [k, k[::-1, ::-1], k[::-1], k[:, ::-1]]
def cost(F, G):
    """area that differs when a piece of F takes the place of one of G: [mirrored G or not][f][g], and the half turn that fits best"""
    nf, ng = len(F['P']), len(G['P']); C = np.zeros((2, nf, ng)); H = np.zeros((2, nf, ng), int)
    A = np.array([p['pic'].ravel() for p in F['P']], np.float32); a = A.sum(1); bf = np.array([p['box'] for p in F['P']]); bg = np.array([p['box'] for p in G['P']])
    V = np.array([[v.ravel() for v in views(p['pic'])] for p in G['P']], np.float32); b = V[:, 0].sum(1)
    I = np.einsum('ip,gvp->vig', A, V); iou = I / (a[None, :, None] + b[None, None] - I)
    # overlap of the two boxes put on top of each other, times the likeness of the stretched outlines
    lo = np.minimum(bf[:, None], bg[None]).prod(2); af = np.array([p['area'] for p in F['P']])[:, None]; ag = np.array([p['area'] for p in G['P']])[None]
    for m in (0, 1):
        x = iou[2 * m:2 * m + 2]; H[m] = x.argmax(0); j = x.max(0); u = lo * np.minimum(af / bf.prod(1)[:, None], ag / bg.prod(1)[None]) * (2 * j / (1 + j)); C[m] = af + ag - 2 * np.minimum(u, np.minimum(af, ag))
    return C, H
def match(F, G):
    """share of the set area that does not fit when F takes over the layout of G (0 = the same set); type-level bound, both mirror states"""
    C, H = cost(F, G); f = [i for i, p in enumerate(F['P']) for _ in range(p['q'])]; g = [i for i, p in enumerate(G['P']) for _ in range(p['q'])]; best = None
    af = np.array([F['P'][i]['area'] for i in f]); ag = np.array([G['P'][i]['area'] for i in g]); n = max(len(f), len(g))
    for m in (0, 1):
        M = np.zeros((n, n)); M[:len(f), :len(g)] = C[m][np.ix_(f, g)]; M[:len(f), len(g):] = af[:, None]; M[len(f):, :len(g)] = ag[None]
        r, c = linear_sum_assignment(M); v = M[r, c].sum() / (F['area'] + G['area']) * 2
        if best is None or v < best[0]: best = (v, m)
    return best
def pairs(blk, Hh, types):
    """symmetric block -> centre and one piece of every pair"""
    k, w, P = blk['k'], blk['w'], [tuple(p) for p in blk['pls']]; vote = []
    for i, p in enumerate(P):
        for q in P[i + 1:]:
            if p[0] == q[0] and abs(p[3] + q[3] - Hh) < 1 and np.cos(p[1] - q[1]) < -.999: vote.append((p[2] + q[2]) % w)
    if not vote: return None
    vote = np.array(vote); d = lambda a, b: np.abs((a - b + w / 2) % w - w / 2); c = vote[np.argmax([(d(vote, x) < 1.).sum() for x in vote])]; free = set(range(len(P))); out = []
    for i, p in enumerate(P):
        if i not in free: continue
        free.discard(i); z = [(d(p[2] + P[j][2], c) + abs(p[3] + P[j][3] - Hh), j) for j in free if P[j][0] == p[0] and np.cos(p[1] - P[j][1]) < -.99]
        if not z or min(z)[0] > 3: return None
        free.discard(min(z)[1]); out.append((p[0], p[1], (p[2] - c / 2) % w, p[3]))
    return out
def carry(F, G, blk, Hh, rng, dens=.80):
    """rough start for F: the pieces of F at the places of the block `blk` of G; only one piece of every pair is returned"""
    half = pairs(blk, Hh, None)
    if half is None: return None
    C, H = cost(F, G); k = blk['k']; m = match(F, G)[1]
    f = [i for i, p in enumerate(F['P']) for _ in range(p['q'] * k // 2)]; n = max(len(f), len(half)); gi = [h[0] for h in half]
    af = np.array([F['P'][i]['area'] for i in f]); M = np.zeros((n, n)); M[:len(f), :len(half)] = C[m][np.ix_(f, gi)]; M[:len(f), len(half):] = 1.5 * af[:, None]; M[len(f):, :len(half)] = np.array([G['P'][i]['area'] for i in gi])[None]
    M[:len(f), :len(half)] += rng.random((len(f), len(half))) * 1e-3
    r, c = linear_sum_assignment(M); w = k * F['area'] / Hh / dens; sx = w / blk['w']; out = []; lost = []
    for a, b in zip(r, c):
        if a >= len(f): continue
        i = f[a]
        if b >= len(half): lost.append(i); continue
        g, rot, x, y = half[b]; p, q = F['P'][i], G['P'][g]; ang = rot + q['phi']
        if m: ang, y = -ang, Hh - y
        # box centre on box centre: the centroids differ by the offset inside the box
        t = ang + np.pi * H[m][i, g]; mid = lambda z: z['lo'] + z['box'] / 2; R = lambda v, s: np.array([np.cos(s) * v[0] - np.sin(s) * v[1], np.sin(s) * v[0] + np.cos(s) * v[1]])
        mg = mid(q) * ([1, -1] if m else [1, 1]); d = R(mg, ang) - R(mid(p), t); out.append((i, float(t - p['phi']), float((x * sx + d[0]) % w), float(y + d[1])))
    for i in lost: out.append((i, float(rng.random() * 6.28), float(rng.random() * w), float(rng.random() * Hh)))
    return dict(k=k, w=float(w), pls=out), len(lost)
