"""Independent checker, written from the contest statement only (no code shared with the solver).
usage: validate.py input.json output.json [--rot45]  -> JSON line {valid, n, WA, util, errors}"""
import json, math, sys
import numpy as np
from shapely import STRtree
from shapely.geometry import Point, Polygon
EPS, GAP = 1e-6, 1.0

def check(inp, out, *, rot45=False):
    L, W = inp['L'], inp['W']
    types = {p['id']: p for p in inp['pieces']}
    area = lambda p: math.pi*p['radius']**2 if 'radius' in p else Polygon(p['vertices']).area
    A = sum(area(p)*p['quantity'] for p in inp['pieces'])
    errs, bad, sets, geoms, rad, owner = [], set(), {}, [], [], []
    for k, pl in enumerate(out['placements']):
        s, t = pl['set_id'], types.get(pl['piece_id'])
        if t is None or not isinstance(s, int): errs.append(f'#{k} unknown piece/set'); bad.add(s); continue
        sets.setdefault(s, {}); sets[s][t['id']] = sets[s].get(t['id'], 0)+1
        if 'radius' in t:
            c = pl['center']; r = t['radius']; g = Point(c); b = (c[0]-r, c[1]-r, c[0]+r, c[1]+r)
        else:
            r = 0.0
            P = np.array([complex(*v) for v in t['vertices']]); Q = np.array([complex(*v) for v in pl['vertices']])
            if len(P) != len(Q): errs.append(f'#{k} vertex count'); bad.add(s); continue
            p0, q0 = P.mean(), Q.mean(); z = np.sum((Q-q0)*np.conj(P-p0)); z /= abs(z)
            F = q0 + z*(P-p0)
            if np.abs(F-Q).max() > EPS: errs.append(f'#{k} not a rigid copy ({np.abs(F-Q).max():.2e})'); bad.add(s)
            rots = inp.get('rotations') or []
            if rots or rot45:
                ang = math.degrees(math.atan2(z.imag, z.real)) % 360
                if rot45 and abs(math.remainder(ang, 45)) > 1e-3:
                    errs.append(f'#{k} rotation {ang:.4f} off the 45 degree grid'); bad.add(s)
                elif rots and min(min(abs(ang-a % 360), 360-abs(ang-a % 360)) for a in rots) > 1e-3: errs.append(f'#{k} rotation {ang:.4f} not allowed'); bad.add(s)
            g = Polygon(np.c_[F.real, F.imag]); b = g.bounds
            if not g.is_valid: errs.append(f'#{k} invalid polygon'); bad.add(s)
        if b[0] < -EPS or b[1] < -EPS or b[2] > L+EPS or b[3] > W+EPS: errs.append(f'#{k} outside fabric {b}'); bad.add(s)
        geoms.append(g); rad.append(r); owner.append(s)
    mingap = math.inf
    if geoms:
        tree = STRtree(geoms); rm = max(rad)
        for i, g in enumerate(geoms):
            for j in tree.query(g.buffer(GAP+rad[i]+rm+0.5)):
                if j <= i: continue
                d = g.distance(geoms[j])-rad[i]-rad[j]; mingap = min(mingap, d)
                if d < GAP-EPS: errs.append(f'gap {d:.6f} between #{i} and #{j}'); bad |= {owner[i], owner[j]}
    for s, c in sets.items():
        if any(c.get(t, 0) != p['quantity'] for t, p in types.items()): errs.append(f'set {s} incomplete'); bad.add(s)
    n = len(set(sets)-bad)
    return dict(valid=not errs, n=n, WA=L*W-n*A, util=n*A/(L*W), ub=L*W/A, mingap=mingap, errors=errs[:5])

if __name__ == '__main__':
    print(json.dumps(check(json.load(open(sys.argv[1])), json.load(open(sys.argv[2])), rot45='--rot45' in sys.argv[3:])))
