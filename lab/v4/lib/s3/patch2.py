s=open('again.py',encoding='utf-8').read()
a="Q = [(i, a, x % w0, y) for i, a, x, y in bl['pls'] if i in C]; n = len(Q);"; assert s.count(a)==1
s=s.replace(a,"Q = pairs([(i, a, x % w0, y) for i, a, x, y in bl['pls'] if i in C], w0)\n    if Q is None: return 'not half-turn symmetric'\n    n = len(Q);")
b="def cut(E, S, w0):"; s=s.replace(b,'''def pairs(F, w0):
    """a saved block lists every piece; keep one of each pair that a half turn maps onto each other"""
    F = list(F); out = []
    while F:
        i, a, x, y = F.pop(0); best = min(((abs((w0 - x - u + w0 / 2) % w0 - w0 / 2) + abs(H - y - v), z) for z, (j, _, u, v) in enumerate(F) if j == i), default=(1e9, 0))
        if best[0] > 3: return None
        F.pop(best[1]); out.append((i, a, x, y))
    return out
'''+b)
s=s.replace("g = int(np.floor(np.median((S[z][0] + S[z][1] - S[s][0] - S[s][1])[o] / 2) / w0));","g = int(np.floor(np.median(S[z][0][o] + S[z][1][o] - S[s][0][o] - S[s][1][o]) / 2 / w0));")
open('again.py','w',encoding='utf-8').write(s)
