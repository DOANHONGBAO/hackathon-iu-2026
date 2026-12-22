"""Generate garment-like test instances (shirts, trousers, T-shirts, jackets, skirts).

Each instance is one style with a size run: a "set" = one bundle (one garment of each size in
the ratio), so the file stays compatible with the qualifier format (complete sets on L x W).
Extra fields: "rotations" (allowed angles in degrees, [] = free), "style", "sizes".
Units: mm. Usage: python gen_real.py OUT_DIR [N=100] [SEED=2026]
"""
import json, math, os, random, sys
from shapely.geometry import Polygon
from shapely.validation import make_valid


def bez(p0, p1, p2, n=8):
    return [((1-t)**2*p0[0]+2*(1-t)*t*p1[0]+t*t*p2[0], (1-t)**2*p0[1]+2*(1-t)*t*p1[1]+t*t*p2[1])
            for t in (i/n for i in range(1, n+1))]


def poly(pts):
    """Clean, counter-clockwise, origin-shifted vertex list rounded to 0.01 mm."""
    g = Polygon(pts)
    if not g.is_valid: g = make_valid(g)
    if g.geom_type != 'Polygon': g = max(g.geoms, key=lambda q: q.area)
    g = g.simplify(0.3)
    from shapely.geometry.polygon import orient
    g = orient(g, 1.0)
    c = list(g.exterior.coords)[:-1]
    mx, my = min(p[0] for p in c), min(p[1] for p in c)
    return [[round(x-mx, 2), round(y-my, 2)] for x, y in c]


# ---------------- piece templates (base size, mm); r = random jitter source ----------------
def shirt_front(r, s):
    w, h = 300*s, 760*s; ah = 230*s; nk = 75*s; sh = 45*s
    p = [(0, 0), (w, 0), (w+r.uniform(5, 20), h-ah)]
    p += bez((w+10, h-ah), (w-40*s, h-ah*0.35), (w-55*s, h-sh))     # armhole
    p += [(nk*1.1, h)]
    p += bez((nk*1.1, h), (nk*1.0, h-nk*0.9), (0, h-nk*1.05))       # neckline
    return p

def shirt_back(r, s):
    w, h = 600*s, 700*s; ah = 210*s
    p = [(0, 0), (w, 0), (w+10, h-ah)]
    p += bez((w+10, h-ah), (w-35*s, h-ah*0.4), (w-50*s, h))
    p += [(50*s, h)]; p += bez((50*s, h), (35*s, h-ah*0.4), (-10, h-ah))
    return p

def yoke(r, s):
    w, h = 560*s, 110*s
    return [(0, 0), (w, 0), (w-20*s, h)] + bez((w-20*s, h), (w/2, h-35*s), (20*s, h))

def sleeve(r, s):
    w, h = 470*s, 600*s; cap = 160*s
    p = [(w*0.18, 0), (w*0.82, 0), (w, h-cap)]
    p += bez((w, h-cap), (w*0.78, h+5), (w/2, h)); p += bez((w/2, h), (w*0.22, h+5), (0, h-cap))
    return p

def collar(r, s):
    w, h = 430*s, 85*s
    return [(0, 0), (w, 0), (w+15*s, h)] + bez((w+15*s, h), (w/2, h+25*s), (-15*s, h))

def collar_stand(r, s):
    w, h = 420*s, 38*s
    return bez((0, 0), (w/2, -12*s), (w, 0)) + [(w+12*s, h*0.6)] + bez((w, h), (w/2, h-12*s), (0, h)) + [(-12*s, h*0.6)]

def cuff(r, s): return [(0, 0), (250*s, 0), (250*s, 65*s), (0, 65*s)]
def placket(r, s): return [(0, 0), (40*s, 0), (40*s, 170*s), (20*s, 185*s), (0, 170*s)]
def pocket(r, s):
    w, h = 125*s, 145*s
    return [(0, 18*s), (w/2, 0), (w, 18*s), (w, h), (0, h)]

def trouser_front(r, s):
    w, h = 290*s, 1040*s; cr = 60*s
    p = [(30*s, 0), (w-10*s, 0), (w+cr*0.4, h*0.62)]
    p += bez((w+cr*0.4, h*0.62), (w+cr*0.1, h*0.70), (w+cr, h*0.72))  # crotch fork
    p += bez((w+cr, h*0.72), (w-10*s, h*0.76), (w-5*s, h))
    p += [(0, h), (-15*s, h*0.6)]
    return p

def trouser_back(r, s):
    w, h = 320*s, 1060*s; cr = 110*s
    p = [(20*s, 0), (w, 0), (w+cr*0.3, h*0.6)]
    p += bez((w+cr*0.3, h*0.6), (w+cr*0.1, h*0.70), (w+cr, h*0.71))
    p += bez((w+cr, h*0.71), (w-10*s, h*0.77), (w-40*s, h))
    p += [(-10*s, h-25*s), (-25*s, h*0.6)]
    return p

def waistband(r, s): return [(0, 0), (900*s, 0), (900*s, 40*s), (0, 40*s)]
def pocket_bag(r, s):
    w, h = 190*s, 300*s
    return [(0, 0), (w, 0), (w, h*0.7)] + bez((w, h*0.7), (w, h), (w*0.4, h)) + [(0, h*0.85)]
def fly(r, s): return [(0, 0), (45*s, 0), (45*s, 160*s)] + bez((45*s, 160*s), (45*s, 200*s), (0, 200*s))
def belt_loop(r, s): return [(0, 0), (12*s, 0), (12*s, 90*s), (0, 90*s)]

def tee_body(r, s):
    w, h = 520*s, 700*s; ah = 210*s; nk = 95*s
    p = [(0, 0), (w, 0), (w, h-ah)]
    p += bez((w, h-ah), (w-30*s, h-ah*0.35), (w-55*s, h))
    p += [(w/2+nk, h)] + bez((w/2+nk, h), (w/2, h-nk*1.1), (w/2-nk, h))
    p += [(55*s, h)] + bez((55*s, h), (30*s, h-ah*0.35), (0, h-ah))
    return p

def tee_sleeve(r, s):
    w, h = 430*s, 220*s; cap = 120*s
    return [(30*s, 0), (w-30*s, 0), (w, h-cap)] + bez((w, h-cap), (w/2, h+20*s), (0, h-cap))

def rib(r, s): return [(0, 0), (480*s, 0), (480*s, 45*s), (0, 45*s)]

def skirt_panel(r, s):
    wt, wb, h = 200*s, 330*s, 620*s
    return [(0, 0), (wb, 0), (wb/2+wt/2, h)] + bez((wb/2+wt/2, h), (wb/2, h+10*s), (wb/2-wt/2, h))

def jacket_front(r, s):
    p = shirt_front(r, s*1.08); return p[:2] + [(p[1][0]+60*s, 120*s)] + p[2:]

def hood(r, s):
    w, h = 300*s, 380*s
    return [(0, 0), (w*0.7, 0)] + bez((w*0.7, 0), (w*1.05, h*0.3), (w, h*0.7)) + bez((w, h*0.7), (w*0.7, h*1.05), (w*0.2, h)) + [(0, h*0.6)]


STYLES = {
    'shirt':   [(shirt_front, 2), (shirt_back, 1), (yoke, 2), (sleeve, 2), (collar, 2), (collar_stand, 2), (cuff, 4), (placket, 2), (pocket, 1)],
    'trouser': [(trouser_front, 2), (trouser_back, 2), (waistband, 1), (pocket_bag, 4), (fly, 2), (belt_loop, 6)],
    'tee':     [(tee_body, 2), (tee_sleeve, 2), (rib, 1)],
    'skirt':   [(skirt_panel, 6), (waistband, 1)],
    'jacket':  [(jacket_front, 2), (shirt_back, 1), (sleeve, 4), (collar, 2), (pocket, 4), (hood, 2), (cuff, 2)],
}
SIZES = ['XS', 'S', 'M', 'L', 'XL', 'XXL']
ROTS = [([0, 180], 0.6), ([0, 90, 180, 270], 0.25), ([], 0.15)]   # [] = free rotation


def make(r, idx):
    style = r.choices(list(STYLES), weights=[3, 3, 2, 1, 1])[0]
    k = r.choices([1, 2], weights=[7, 3])[0]             # sizes in one set (bundle)
    start = r.randint(0, len(SIZES)-k)
    sizes = {SIZES[start+i]: 1 for i in range(k)}
    W = r.choice([1400, 1440, 1500, 1520, 1550, 1600])
    rots = r.choices([a for a, _ in ROTS], weights=[w for _, w in ROTS])[0]
    pieces, n = [], 0
    for size, cnt in sizes.items():
        s = (1 + 0.045*(SIZES.index(size)-2)) * r.uniform(0.97, 1.03)
        for fn, q in STYLES[style]:
            sx = s*r.uniform(0.95, 1.05)
            pts = fn(r, sx)
            if GRAIN == 'x': pts = [(y, -x) for x, y in pts]   # grain line along the fabric length, as in real markers
            pieces.append({'id': f'piece{n}', 'quantity': q*cnt, 'vertices': poly(pts),
                           'name': f'{fn.__name__}_{size}'}); n += 1
    area = sum(Polygon(p['vertices']).area*p['quantity'] for p in pieces)
    return {'L': 6000, 'W': W, 'style': style, 'sizes': sizes, 'rotations': rots,
            'set_area_m2': round(area/1e6, 4), 'pieces': pieces}


GRAIN = 'y'
if __name__ == '__main__':
    GRAIN = sys.argv[4] if len(sys.argv) > 4 else 'x'   # 'x' = grain along length (real markers); 'y' = old data/real100
    out = sys.argv[1]; N = int(sys.argv[2]) if len(sys.argv) > 2 else 100
    r = random.Random(int(sys.argv[3]) if len(sys.argv) > 3 else 2026)
    os.makedirs(out, exist_ok=True)
    for i in range(N):
        inst = make(r, i)
        json.dump(inst, open(f'{out}/real_{i:03d}.json', 'w'), separators=(',', ':'))
    print('wrote', N, 'files to', out)
