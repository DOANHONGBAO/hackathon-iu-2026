"""Independent checker, written from the contest statement only (no code shared with the solver).
usage: validate.py input.json output.json [--rot 180|free]  -> JSON line {valid, n, WA, util, errors}
--rot D also requires every polygon to be the input polygon turned by a multiple of D degrees.
The contest statement itself allows any angle, which is --rot free."""
import json, math, sys
import numpy as np
from shapely import STRtree
from shapely.geometry import Point, Polygon
EPS, GAP = 1e-6, 1.0

def rot_step(s):
    """'free' -> None, otherwise the step in degrees, which must divide 360"""
    if s == 'free': return None
    d = int(s)
    if d <= 0 or 360 % d: raise ValueError(f"rot must be 'free' or divide 360, got {s}")
    return d

def check(inp, out, rot='180'):
    step = rot_step(rot)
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
            if step is not None: # refit with the nearest allowed angle and hold it to the same tolerance
                a = math.radians(round(math.degrees(math.atan2(z.imag, z.real))/step)*step); e = np.abs(q0+complex(math.cos(a), math.sin(a))*(P-p0)-Q).max()
                if e > EPS: errs.append(f'#{k} angle {math.degrees(math.atan2(z.imag, z.real)):.6f} is not a multiple of {step}'); bad.add(s)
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
    a = sys.argv[1:]; rot = '180'
    if '--rot' in a: i = a.index('--rot'); rot = a[i+1]; del a[i:i+2]
    r = check(json.load(open(a[0], encoding='utf-8')), json.load(open(a[1], encoding='utf-8')), rot)
    if r['mingap'] == math.inf: r['mingap'] = None
    print(json.dumps(r))
