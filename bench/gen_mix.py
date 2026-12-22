"""Mixed garment-piece tests: each "set" is a random jumble of garment pieces (from any style and
size), sized like the qualifier sets (7-16 piece types, quantity 1-4, 0.25-0.8 m2 per set).
Grain line along the fabric length. Same JSON as the qualifier plus "rotations" and per-piece "name".
Usage: python gen_mix.py OUT_DIR [N=100] [SEED=2027]"""
import json, os, random, sys
from shapely.geometry import Polygon
import gen_real as G

SHAPES = [G.shirt_front, G.shirt_back, G.yoke, G.sleeve, G.collar, G.collar_stand, G.cuff, G.placket,
          G.pocket, G.trouser_front, G.trouser_back, G.waistband, G.pocket_bag, G.fly, G.belt_loop,
          G.tee_body, G.tee_sleeve, G.rib, G.skirt_panel, G.jacket_front, G.hood]

def make(r):
    W = r.choice([1400, 1440, 1500, 1520, 1550, 1600])
    rots = r.choices([a for a, _ in G.ROTS], weights=[w for _, w in G.ROTS])[0]
    while True:
        n = r.randint(7, 16); pieces = []; base = r.uniform(0.55, 1.1)   # child to adult sizes
        for i in range(n):
            fn = r.choice(SHAPES); s = base * r.uniform(0.9, 1.1)
            pts = [(y, -x) for x, y in fn(r, s)]          # grain along the length
            q = r.choices([1, 2, 3, 4], weights=[4, 4, 1, 1])[0]
            pieces.append({'id': f'piece{i}', 'quantity': q, 'vertices': G.poly(pts), 'name': fn.__name__})
        area = sum(Polygon(p['vertices']).area * p['quantity'] for p in pieces) / 1e6
        if 0.25 <= area <= 0.8: break
    return {'L': 6000, 'W': W, 'rotations': rots, 'set_area_m2': round(area, 4), 'pieces': pieces}

if __name__ == '__main__':
    out = sys.argv[1]; N = int(sys.argv[2]) if len(sys.argv) > 2 else 100
    r = random.Random(int(sys.argv[3]) if len(sys.argv) > 3 else 2027); os.makedirs(out, exist_ok=True)
    for i in range(N): json.dump(make(r), open(f'{out}/mix_{i:03d}.json', 'w'), separators=(',', ':'))
    print('wrote', N, 'files to', out)
