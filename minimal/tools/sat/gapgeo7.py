"""v7 gap realization: monotone vertical/45/vertical doglegs (one or two jogs) per leg, exact clearance checks.
Legs: one leg YA->YB on the net's layer, or (variant V, swap) two legs YA->YM, YM->YB joined by a via at (XM, YM).
Layers I1, I4, F.  F legs also avoid top-side pads/tracks (geo.json) and keep >= RREF from every In1 track centreline
(reference rule).  usage: python3 gapgeo7.py sol.json opts.json out.json"""
import math, sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

SOL = pg.read_json(sys.argv[1]); D = pg.read_json(sys.argv[2]); OUT = sys.argv[3]
YA, YB = D['YA'], D['YB']
NI = pg.read_json('nets.json')
G = pg.read_json('geo.json')
W = 0.09; CLR = 0.09; VCLR = 0.1 + 0.2 + W / 2      # 0.4/0.2 gap via: hole r + hole clr + hw
RREF = float(__import__("os").environ.get("RREF", "0.30"))
GAPV = [(104.6, 112.3), (98.9, 113.3), (107.0, 116.4), (100.4, 118.5), (107.4, 119.0)]
SVCLR = max(0.175 + 0.09, 0.075 + 0.2) + W / 2       # 0.35/0.15 swap via to track centre
YM = SOL.get('YM', None)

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

def rectseg(r, s):
    x0, y0, x1, y1 = r; ax, ay, bx, by = s
    if x0 <= ax <= x1 and y0 <= ay <= y1: return 0.0
    return min(segseg(s, e) for e in [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)])

def clean(pts):
    out = []
    for p in pts:
        p = (round(p[0], 4), round(p[1], 4))
        if not out or math.dist(out[-1], p) > 1e-6: out.append(p)
    return [(out[i][0], out[i][1], out[i + 1][0], out[i + 1][1]) for i in range(len(out) - 1)]

def dog(xa, ya, xb, yb, t):
    d = abs(xb - xa)
    if t < ya - 1e-9 or t + d > yb + 1e-9: return None
    return clean([(xa, ya), (xa, t), (xb, t + d), (xb, yb)])

def dog2(xa, ya, xm, xb, yb, t1, t2):
    d1, d2 = abs(xm - xa), abs(xb - xm)
    if t1 < ya - 1e-9 or t1 + d1 > t2 + 1e-9 or t2 + d2 > yb + 1e-9: return None
    return clean([(xa, ya), (xa, t1), (xm, t1 + d1), (xm, t2), (xb, t2 + d2), (xb, yb)])

# fixed copper of other nets in/near the gap (all layers), from the pre-route board
FSEG = [(t['l'], t['x1'], t['y1'], t['x2'], t['y2'], t['w'] / 2, t['net']) for t in G['tracks']
        if min(t['y1'], t['y2']) < YB + 1 and max(t['y1'], t['y2']) > YA - 1]
FPAD = [(p['x'] - p['w'] / 2, p['y'] - p['h'] / 2, p['x'] + p['w'] / 2, p['y'] + p['h'] / 2, p['net']) for p in G['pads']
        if 'F' in p['lay'] and YA - 1 < p['y'] < YB + 1]
ENDV = [(v[0], v[1], D['opts'][k]['net']) for k in SOL['sel'] for v in D['opts'][k]['vias']]
EVCLR = max(0.175 + 0.09, 0.075 + 0.2) + W / 2
SWV = []                                             # (x, y, net) swap vias
SWAPSET = set(SOL.get('swap', []))
CUR = [None]
PLACED = {'I1': [], 'I4': [], 'F': []}               # (seg, net)

def ok(layer, segs):
    n = CUR[0]
    for s in segs:
        for (vx, vy) in GAPV:
            if pseg(vx, vy, *s) < VCLR - 1e-6: return False
        for (vx, vy, vn) in ENDV + SWV:
            if vn != n and min(s[1], s[3]) - 2.0 < vy < max(s[1], s[3]) + 2.0 and pseg(vx, vy, *s) < (SVCLR if (vx, vy, vn) in SWV else EVCLR) - 1e-6: return False
        for q, qn in PLACED[layer]:
            if qn != n and segseg(s, q) < W + CLR - 1e-6: return False
        for (fl, x1, y1, x2, y2, hw, fn) in FSEG:
            if fn == n: continue
            if fl == layer and segseg(s, (x1, y1, x2, y2)) < W / 2 + hw + CLR - 1e-6: return False
            if layer == 'F' and fl == 'I1' and segseg(s, (x1, y1, x2, y2)) < RREF - 1e-6: return False
        if layer == 'F':
            for (x0, y0, x1, y1, pn) in FPAD:
                if pn != n and rectseg((x0, y0, x1, y1), s) < W / 2 + CLR - 1e-6: return False
            for q, qn in PLACED['I1']:
                if segseg(s, q) < RREF - 1e-6: return False
    return True

def place_leg(n, layer, xa, ya, xb, yb):
    CUR[0] = n
    d = abs(xb - xa)
    ts = [round(ya + 0.05 * k, 3) for k in range(int(max(0, (yb - ya - d)) / 0.05) + 1)]
    for t in ts:
        segs = dog(xa, ya, xb, yb, t)
        if segs and ok(layer, segs): return segs
    e = NI[n]; lo = min(e['U1'][1], e['U2'][1]) - 2.0 + W / 2; hi = max(e['U1'][1], e['U2'][1]) + 2.0 - W / 2
    xms = sorted({v for v in (round(min(xa, xb) - 1.5 + 0.1 * k, 2) for k in range(int((d + 3) / 0.1) + 1)) if lo <= v <= hi},
                 key=lambda v: abs(v - (xa + xb) / 2))
    for xm in xms:
        for t1 in [round(ya + 0.1 * k, 2) for k in range(0, int((yb - ya) / 0.1) + 1, 2)]:
            for t2 in [round(t1 + abs(xm - xa) + 0.1 * k, 2) for k in range(0, int((yb - ya) / 0.1) + 1, 2)]:
                segs = dog2(xa, ya, xm, xb, yb, t1, t2)
                if segs and ok(layer, segs): return segs
    return None

# legs per net
LEGS = {}
for n in SOL['routed']:
    lu = SOL['layer'][n]; ll = SOL.get('layer_lo', {}).get(n, lu)
    if n in SOL.get('swap', []):
        LEGS[n] = None                                   # searched last: free (XM, YM) against placed geometry
        continue
    if False:
        pass
    else:
        LEGS[n] = [(lu, SOL['XA'][n], YA, SOL['XB'][n], YB)]

res = {}; fails = []
SWAP_FIRST = True
import os as _os
SKIP = {kv.split(':')[0]: int(kv.split(':')[1]) for kv in _os.environ.get('SWAPSEL', '').split(',') if kv}
# swap nets: search (XM, YM) and both legs against everything placed; the via must clear all layers
VIAS_ALL = [(x, y) for (x, y) in GAPV] + [(x, y) for (x, y, _) in ENDV]
def via_ok(n, x, y):
    for (vx, vy, vn) in ENDV + SWV:
        if vn != n and math.hypot(vx - x, vy - y) < 0.35 + 0.09 - 1e-6: return False
    for (vx, vy) in GAPV:
        if math.hypot(vx - x, vy - y) < 0.2 + 0.175 + 0.09 - 1e-6: return False
    for lay in PLACED:
        for q, qn in PLACED[lay]:
            if qn != n and pseg(x, y, *q) < SVCLR - 1e-6: return False
    for (fl, x1, y1, x2, y2, hw, fn) in FSEG:
        if fn != n and pseg(x, y, x1, y1, x2, y2) < 0.175 + hw + 0.09 - 1e-6: return False
    for (x0, y0, x1, y1, pn) in FPAD:
        if pn != n and math.hypot(max(x0 - x, 0, x - x1), max(y0 - y, 0, y - y1)) < 0.175 + 0.09 - 1e-6: return False
    return True
import collections as _c
for n in sorted(SWAPSET):
    DG = _c.Counter()
    lu, ll = SOL['layer'][n], SOL['layer_lo'][n]; xa, xb = SOL['XA'][n], SOL['XB'][n]
    e = NI[n]; lo = min(e['U1'][1], e['U2'][1]) - 2.0 + W / 2; hi = max(e['U1'][1], e['U2'][1]) + 2.0 - W / 2
    best = None
    xs = sorted({round(lo + 0.05 * k, 3) for k in range(int((hi - lo) / 0.05) + 1)}, key=lambda v: abs(v - (xa + xb) / 2))
    yms = [round(YA + 0.3 + 0.1 * k, 2) for k in range(int((YB - YA - 0.6) / 0.1) + 1)]
    if YM is not None: yms.sort(key=lambda v: abs(v - YM))
    if 'XM' in SOL: xs.sort(key=lambda v: abs(v - SOL['XM'][n]))
    for ym in yms:
        for xm in xs:
            if abs(xm - xa) > ym - YA - 0.05 or abs(xb - xm) > YB - ym - 0.05: continue
            if not via_ok(n, xm, ym): continue
            DG['via'] += 1
            CUR[0] = n
            l1 = place_leg(n, lu, xa, YA, xm, ym)
            if not l1: continue
            DG['leg1'] += 1
            PLACED[lu] += [(s_, n) for s_ in l1]
            l2 = place_leg(n, ll, xm, ym, xb, YB)
            if l2 and SKIP.get(n.replace('DRAM_', ''), 0) > 0:
                SKIP[n.replace('DRAM_', '')] -= 1; l2 = None
            if l2:
                PLACED[ll] += [(s_, n) for s_ in l2]; SWV.append((xm, ym, n))
                res.setdefault(n, {})[0] = (lu, l1); res[n][1] = (ll, l2); best = (xm, ym); break
            PLACED[lu] = [q for q in PLACED[lu] if q[1] != n]
        if best: break
    print('swap search', n.replace('DRAM_', ''), dict(DG), 'layers', lu, '->', ll, 'xa', xa, 'xb', xb)
    if best: LEGS[n] = [None, None]; print('swap', n.replace('DRAM_', ''), 'via at', best)
    else: fails.append(n); LEGS[n] = [None, None]
for layer in ('I1', 'I4', 'F'):                     # F last: it must clear every In1 track
    legs = [(n, i, L) for n, Ls in LEGS.items() if Ls for i, L in enumerate(Ls) if L and L[0] == layer]
    # right movers rightmost first, left movers leftmost first, straight first (same heuristic as v6)
    def key(it):
        n, i, (l, xa, ya, xb, yb) = it
        mv = 0 if abs(xb - xa) < 1e-6 else (1 if xb > xa else 2)
        return (mv, -xa if mv == 1 else xa)
    best = None
    order = sorted(legs, key=key)
    for attempt in range(4):
        saved = list(PLACED[layer]); r = {}; f = []
        for n, i, (l, xa, ya, xb, yb) in order:
            segs = place_leg(n, l, xa, ya, xb, yb)
            if segs is None: f.append(n); continue
            PLACED[layer] += [(s, n) for s in segs]; r[(n, i)] = (l, segs)
        if best is None or len(f) < len(best[1]): best = (r, f, list(PLACED[layer]))
        if not f: break
        PLACED[layer] = saved
        order = [it for it in order if it[0] in f] + [it for it in order if it[0] not in f]
    r, f, pl = best; PLACED[layer] = pl
    for (n, i), v in r.items(): res.setdefault(n, {})[i] = v
    fails += f
fails = sorted(set(fails))
out = {}
for n, legs in res.items():
    if n in fails or len(legs) != len(LEGS[n]): continue
    out[n] = [[l, *s] for i in sorted(legs) for l, segs in [legs[i]] for s in segs]
pg.write_json(OUT, {'gap': out, 'fails': fails, 'swapvias': [[x, y, n] for x, y, n in SWV if n in out]})
print('gap realized', len(out), 'fails', [f.replace('DRAM_', '') for f in fails])
