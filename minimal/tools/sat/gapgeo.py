"""Gap realization (pure python): per layer, monotone dogleg (vertical, 45deg, vertical) from (xA,YA) to (xB,YB),
jog height chosen greedily with exact clearance checks.  usage: python3 gapgeo.py sol.json opts.json out.json"""
import math, sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

SOL = pg.read_json(sys.argv[1]); D = pg.read_json(sys.argv[2]); OUT = sys.argv[3]
YA, YB = D['YA'], D['YB']
NI = pg.read_json('nets.json')
W = 0.09; CLR = 0.09; VCLR = 0.1 + 0.2 + W / 2      # 0.4/0.2 gap via: hole r + hole clr + hw
GAPV = [(104.6, 112.3), (98.9, 113.3), (107.0, 116.4), (100.4, 118.5), (107.4, 119.0)]

def pseg(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay; L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)

def segseg(a, b):
    (ax, ay, bx, by), (cx, cy, dx, dy) = a, b
    def o(p, q, r): return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    A, B, C, Dd = (ax, ay), (bx, by), (cx, cy), (dx, dy)
    if o(A, B, C) * o(A, B, Dd) < 0 and o(C, Dd, A) * o(C, Dd, B) < 0: return 0.0
    return min(pseg(ax, ay, cx, cy, dx, dy), pseg(bx, by, cx, cy, dx, dy), pseg(cx, cy, ax, ay, bx, by), pseg(dx, dy, ax, ay, bx, by))

def dog(xa, xb, t):
    d = abs(xb - xa)
    pts = [(xa, YA), (xa, t), (xb, t + d), (xb, YB)]
    out = []
    for p in pts:
        p = (round(p[0], 4), round(p[1], 4))
        if not out or math.dist(out[-1], p) > 1e-6: out.append(p)
    return [(out[i][0], out[i][1], out[i + 1][0], out[i + 1][1]) for i in range(len(out) - 1)]

ENDV = [(v[0], v[1], D['opts'][k]['net']) for k in SOL['sel'] for v in D['opts'][k]['vias']]
EVCLR = max(0.175 + 0.09, 0.075 + 0.2) + W / 2
CUR = [None]
def ok(segs, placed):
    for s in segs:
        for (vx, vy) in GAPV:
            if pseg(vx, vy, *s) < VCLR - 1e-6: return False
        for (vx, vy, vn) in ENDV:
            if vn != CUR[0] and abs(vy - s[1]) < 1.5 and pseg(vx, vy, *s) < EVCLR - 1e-6: return False
        for q in placed:
            if segseg(s, q) < W + CLR - 1e-6: return False
    return True

def dog2(xa, xm, xb, t1, t2):
    d1, d2 = abs(xm - xa), abs(xb - xm)
    pts = [(xa, YA), (xa, t1), (xm, t1 + d1), (xm, t2), (xb, t2 + d2), (xb, YB)]
    if t1 < YA - 1e-9 or t1 + d1 > t2 + 1e-9 or t2 + d2 > YB + 1e-9: return None
    out = []
    for p in pts:
        p = (round(p[0], 4), round(p[1], 4))
        if not out or math.dist(out[-1], p) > 1e-6: out.append(p)
    return [(out[i][0], out[i][1], out[i + 1][0], out[i + 1][1]) for i in range(len(out) - 1)]

def place_layer(nets, prio):
    placed = []; res = {}; fails = []
    R = sorted([n for n in nets if SOL['XB'][n] > SOL['XA'][n] + 1e-6], key=lambda n: (n not in prio, -SOL['XA'][n]))
    Lm = sorted([n for n in nets if SOL['XB'][n] < SOL['XA'][n] - 1e-6], key=lambda n: (n not in prio, SOL['XA'][n]))
    St = [n for n in nets if abs(SOL['XB'][n] - SOL['XA'][n]) <= 1e-6]
    for n in St:
        CUR[0] = n
        segs = dog(SOL['XA'][n], SOL['XB'][n], YA)
        if ok(segs, placed): placed += segs; res[n] = segs
        else: fails.append(n)
    for group in (R, Lm):
        tmin = YA
        for n in group:
            CUR[0] = n
            xa, xb = SOL['XA'][n], SOL['XB'][n]; d = abs(xb - xa); done = False
            ts = [round(YA + 0.05 * k, 3) for k in range(int((YB - YA - d) / 0.05) + 1)]
            for t in [t for t in ts if t >= tmin - 1e-9] + [t for t in ts if t < tmin - 1e-9]:
                segs = dog(xa, xb, t)
                if ok(segs, placed): placed += segs; res[n] = segs; tmin = t; done = True; break
            if not done:
                _e = NI[n]; _lo = min(_e['U1'][1], _e['U2'][1]) - 2.0 + W / 2; _hi = max(_e['U1'][1], _e['U2'][1]) + 2.0 - W / 2
                for xm in sorted({v for v in (round(min(xa, xb) - 1.5 + 0.1 * k, 2) for k in range(int((abs(xb - xa) + 3) / 0.1) + 1)) if _lo <= v <= _hi}, key=lambda v: abs(v - (xa + xb) / 2)):
                    for t1 in [round(YA + 0.1 * k, 2) for k in range(0, 76, 2)]:
                        for t2 in [round(t1 + abs(xm - xa) + 0.1 * k, 2) for k in range(0, 76, 2)]:
                            segs = dog2(xa, xm, xb, t1, t2)
                            if segs and ok(segs, placed): placed += segs; res[n] = segs; done = True; break
                        if done: break
                    if done: break
            if not done: fails.append(n)
    return res, fails

res = {}; fails = []
for layer in ('I1', 'I4'):
    nets = [n for n in SOL['routed'] if SOL['layer'][n] == layer]
    best = None; prio = set()
    for it in range(4):
        r, f = place_layer(nets, prio)
        if best is None or len(f) < len(best[1]): best = (r, f)
        if not f: break
        prio |= set(f)
    res.update(best[0]); fails += best[1]
pg.write_json(OUT, {'gap': {n: [[*s] for s in v] for n, v in res.items()}, 'fails': fails})
print('gap realized', len(res), 'fails', fails)
import sys as _s; _s.exit()
for layer in ('I1', 'I4'):
    nets = [n for n in SOL['routed'] if SOL['layer'][n] == layer]
    R = sorted([n for n in nets if SOL['XB'][n] > SOL['XA'][n] + 1e-6], key=lambda n: -SOL['XA'][n])   # right movers: rightmost first
    Lm = sorted([n for n in nets if SOL['XB'][n] < SOL['XA'][n] - 1e-6], key=lambda n: SOL['XA'][n])  # left movers: leftmost first
    St = [n for n in nets if abs(SOL['XB'][n] - SOL['XA'][n]) <= 1e-6]
    placed = []
    for n in St:
        segs = dog(SOL['XA'][n], SOL['XB'][n], YA)
        if not ok(segs, placed): fails.append(n); continue
        placed += segs; res[n] = segs
    for group in (R, Lm):
        tmin = YA
        for n in group:
            xa, xb = SOL['XA'][n], SOL['XB'][n]; d = abs(xb - xa)
            done = False
            ts = [round(YA + 0.05 * k, 3) for k in range(int((YB - YA - d) / 0.05) + 1)]
            # prefer t >= tmin (stagger rule), earliest first; fall back to any t
            for t in [t for t in ts if t >= tmin - 1e-9] + [t for t in ts if t < tmin - 1e-9]:
                segs = dog(xa, xb, t)
                if ok(segs, placed):
                    placed += segs; res[n] = segs; tmin = t; done = True; break
            if not done: fails.append(n)
pg.write_json(OUT, {'gap': {n: [[*s] for s in v] for n, v in res.items()}, 'fails': fails})
print('gap realized', len(res), 'fails', fails)
