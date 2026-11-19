"""Generate per-net end options (U1 side, U2 side) with exact geometry, filter against fixed copper,
and compute pairwise conflicts between options of different nets.  Pure numpy (+numba for conflicts).

Every route: <=2 vias, monotone in y (except the local B.Cu stub inside the U2 field), F.Cu unused,
B.Cu only for <=3 mm escapes.  Output: opts.json
"""
import json, math, itertools, sys, collections
import numpy as np
from numba import njit

G = json.load(open('geo.json'))
NETS = json.load(open('nets.json'))
VIPOK = json.load(open('../r3/vipok.json'))

YA, YB = 112.0, 119.6            # cut lines (inner layers) bounding the order-model gap
WF = 0.09                        # escape / field track width
CL = 0.09                        # copper clearance (net class)
HC = 0.20                        # hole clearance
VD, VDR = 0.35, 0.15             # new via / VIP
BMAX = 3.0                       # max B.Cu escape length
INNER = ('I1', 'I4')

def r2(v): return round(v, 3)

# ---------------- fixed obstacles ----------------
# circle: (layer|'*', x, y, r_cu, r_hole, net) ; seg: (layer, x1,y1,x2,y2, hw, net) ; rect: (layer,x0,y0,x1,y1,net)
circ, segs, rects = [], [], []
for v in G['vias']:
    circ.append(('*', v['x'], v['y'], v['d'] / 2 if v['d'] else 0.2, v['drill'] / 2, v['net']))
for t in G['tracks']:
    if t['l'] in ('B', 'I1', 'I4', 'F'):
        segs.append((t['l'], t['x1'], t['y1'], t['x2'], t['y2'], t['w'] / 2, t['net']))
for p in G['pads']:
    for lay in ('B', 'F'):
        if lay not in p['lay']: continue
        if p['ref'] in ('U1', 'U2'):
            circ.append((lay, p['x'], p['y'], 0.175, 0.0, p['net']))
        else:
            rects.append((lay, p['x'] - p['w'] / 2, p['y'] - p['h'] / 2, p['x'] + p['w'] / 2, p['y'] + p['h'] / 2, p['net']))
    if p['drill'] > 0:
        circ.append(('*', p['x'], p['y'], max(p['w'], p['h']) / 2, p['drill'] / 2, p['net']))

def pseg(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay; L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)

def segseg(a, b):
    (ax, ay, bx, by), (cx, cy, dx, dy) = a, b
    def ccw(p, q, r): return (r[1] - p[1]) * (q[0] - p[0]) - (q[1] - p[1]) * (r[0] - p[0])
    A, B, C, D = (ax, ay), (bx, by), (cx, cy), (dx, dy)
    d1, d2, d3, d4 = ccw(C, D, A), ccw(C, D, B), ccw(A, B, C), ccw(A, B, D)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 * d2 < 0 and d3 * d4 < 0: return 0.0
    return min(pseg(ax, ay, cx, cy, dx, dy), pseg(bx, by, cx, cy, dx, dy), pseg(cx, cy, ax, ay, bx, by), pseg(dx, dy, ax, ay, bx, by))

def rectseg(r, s):
    x0, y0, x1, y1 = r
    ax, ay, bx, by = s
    if x0 <= ax <= x1 and y0 <= ay <= y1: return 0.0
    edges = [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)]
    return min(segseg(s, e) for e in edges)

def fixed_ok(net, osegs, ovias):
    """option primitives vs fixed copper of OTHER nets"""
    for (l, x1, y1, x2, y2, hw) in osegs:
        bx0, bx1, by0, by1 = min(x1, x2) - 1, max(x1, x2) + 1, min(y1, y2) - 1, max(y1, y2) + 1
        for (cl, cx, cy, rc, rh, cn) in circ:
            if cn == net or not (bx0 < cx < bx1 and by0 < cy < by1): continue
            if cl != '*' and cl != l: continue
            need = hw + max(rc + CL, (rh + HC) if rh > 0 else 0)
            if pseg(cx, cy, x1, y1, x2, y2) < need - 1e-6: return False
        for (sl, sx1, sy1, sx2, sy2, shw, sn) in segs:
            if sn == net or sl != l: continue
            if segseg((x1, y1, x2, y2), (sx1, sy1, sx2, sy2)) < hw + shw + CL - 1e-6: return False
        if True:
            for (rl, a, b_, c, d, rn) in rects:
                if rl != l or rn == net or c < bx0 or a > bx1 or d < by0 or b_ > by1: continue
                if rectseg((a, b_, c, d), (x1, y1, x2, y2)) < hw + CL - 1e-6: return False
    for (vx, vy) in ovias:
        for (cl, cx, cy, rc, rh, cn) in circ:
            if cn == net or abs(cx - vx) > 1.5 or abs(cy - vy) > 1.5: continue
            need = max(VD / 2 + rc + CL, VDR / 2 + rc + HC, (rh + HC + VD / 2) if rh > 0 else 0, (rh + VDR / 2 + 0.1) if rh > 0 else 0)
            if math.hypot(cx - vx, cy - vy) < need - 1e-6: return False
        for (sl, sx1, sy1, sx2, sy2, shw, sn) in segs:
            if sn == net: continue
            if pseg(vx, vy, sx1, sy1, sx2, sy2) < shw + max(VD / 2 + CL, VDR / 2 + HC) - 1e-6: return False
        for (rl, a, b_, c, d, rn) in rects:
            if rn == net: continue
            dx = max(a - vx, 0, vx - c); dy = max(b_ - vy, 0, vy - d)
            if math.hypot(dx, dy) < max(VD / 2 + CL, VDR / 2 + HC) - 1e-6: return False
    return True

def poly(pts):
    out = []
    for p in pts:
        p = (r2(p[0]), r2(p[1]))
        if not out or (abs(out[-1][0] - p[0]) > 1e-6 or abs(out[-1][1] - p[1]) > 1e-6): out.append(p)
    return out

def plen(pts): return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))

def path45(p0, xl, y_end, monotone_up=False):
    """from p0 go 45deg to vertical line xl (moving in +y, or -y if monotone_up), then vertical to y_end"""
    x0, y0 = p0; d = abs(xl - x0); s = -1 if monotone_up else 1
    return poly([(x0, y0), (xl, y0 + s * d), (xl, y_end)])

def lines_around(x, ball_ys_below_has_ball):
    """candidate vertical escape lines near column x"""
    L = []
    for c in (-0.4, 0.4):
        for o in (-0.09, 0.0, 0.09):
            L.append(r2(x + c + o))
    if not ball_ys_below_has_ball:
        L.append(r2(x))
    return L

U1BALLS = {(round(p['x'], 2), round(p['y'], 2)) for p in G['pads'] if p['ref'] == 'U1'}
U2BALLS = {(round(p['x'], 2), round(p['y'], 2)) for p in G['pads'] if p['ref'] == 'U2'}
VIAS_AT = {(round(v['x'], 2), round(v['y'], 2)) for v in G['vias']}

def u1_options(net, info):
    num, x, y, vip = info['U1']
    opts = []
    has_below = any((round(x, 2), round(y + 0.8 * k, 2)) in U1BALLS for k in range(1, 6))
    can_vip = vip or VIPOK.get('U1:' + net, False)
    # inner start at ball (existing or new VIP)
    if can_vip:
        inner_lines = [r2(x + c + o) for c in (-0.4, 0.0, 0.4) for o in (-0.1, 0.0, 0.1)]
        for l in INNER:
            for xl in inner_lines:
                pts = path45((x, y), xl, YA)
                osegs = [(l, *pts[i], *pts[i + 1], WF / 2) for i in range(len(pts) - 1)]
                ovias = [] if vip else [(x, y)]
                opts.append(dict(kind='vip' if vip else 'newvip', layer=l, xA=r2(xl), segs=osegs, vias=ovias, blen=0.0,
                                 ilen=plen(pts)))
            # lateral: 45deg into the row channel below, run sideways, then down (monotone in y)
            for sgn in (-1, 1):
                for yh in [r2(y + 0.4 + 0.8 * k) for k in range(0, 6) if y + 0.4 + 0.8 * k < 110.0]:
                    x1 = r2(x + sgn * 0.4)
                    for dx in [0.8 * j for j in range(1, 9)]:
                        xl = r2(x1 + sgn * dx)
                        pts = poly([(x, y), (x1, y + 0.4), (x1, yh), (xl, yh), (xl, YA)])
                        osegs = [(l, *pts[i], *pts[i + 1], WF / 2) for i in range(len(pts) - 1)]
                        ovias = [] if vip else [(x, y)]
                        opts.append(dict(kind='vip' if vip else 'newvip', layer=l, xA=r2(xl), segs=osegs, vias=ovias, blen=0.0,
                                         ilen=plen(pts)))
    # B.Cu escape + via
    for xl in lines_around(x, has_below):
        for yv in (110.4, 111.2, 112.0):
            for dv in (-1.2, -0.8, -0.4, 0.0, 0.4, 0.8, 1.2):
                vx = r2(xl + dv)
                pts = poly([(x, y), (xl, y + abs(xl - x)), (xl, yv - abs(vx - xl)), (vx, yv)])
                if pts[1][1] > yv - abs(vx - xl) + 1e-6 and len(pts) > 2:
                    continue
                bl = plen(pts)
                if bl > BMAX: continue
                bsegs = [('B', *pts[i], *pts[i + 1], WF / 2) for i in range(len(pts) - 1)]
                for l in INNER:
                    isegs = [] if yv >= YA else [(l, vx, yv, vx, YA, WF / 2)]
                    opts.append(dict(kind='bvia', layer=l, xA=vx, segs=bsegs + isegs, vias=[(vx, yv)], blen=bl,
                                     ilen=max(0.0, YA - yv)))
    return opts

def u2_options(net, info):
    num, x, y, vip = info['U2']
    opts = []
    north = y < 125.4
    can_vip = vip or VIPOK.get('U2:' + net, False)
    lines = [r2(x + c + o) for c in [0.4 * k for k in range(-5, 6)] for o in (-0.1, 0.0, 0.1)]
    if can_vip:
        for l in INNER:
            for xl in lines:
                pts = poly([(xl, YB), (xl, y - abs(x - xl)), (x, y)])
                if y - abs(x - xl) < YB: continue
                osegs = [(l, *pts[i], *pts[i + 1], WF / 2) for i in range(len(pts) - 1)]
                opts.append(dict(kind='vip' if vip else 'newvip', layer=l, xB=r2(xl), segs=osegs,
                                 vias=[] if vip else [(x, y)], blen=0.0, ilen=plen(pts)))
    # via sites
    sites = []
    if north:
        sites += [(r2(x + d), vy) for vy in (120.6, 121.4) for d in (-0.8, -0.4, 0.0, 0.4, 0.8)]
    sites += [(r2(x + d), vy) for vy in (124.6, 125.4, 126.2) for d in (-0.8, -0.4, 0.0, 0.4, 0.8)]
    if not north:
        sites += [(r2(x + d), vy) for vy in (129.4, 130.2) for d in (-0.4, 0.0, 0.4)]
    for (vx, vy) in sites:
        # B.Cu stub from via to ball (local escape inside U2 field)
        up = vy > y          # via is south of ball -> stub goes north
        bopts = []
        has_between = any(min(vy, y) < by < max(vy, y) and abs(bx - x) < 0.01 for (bx, by) in U2BALLS)
        blines = [r2(x + c + o) for c in (-0.4, 0.4) for o in (-0.09, 0.0, 0.09)] + ([] if has_between else [r2(x)])
        for xl in blines:
            s = 1 if vy > y else -1        # direction from ball toward via in y
            p1 = (xl, y + s * abs(xl - x))
            p2 = (xl, vy - s * abs(vx - xl))
            if (p2[1] - p1[1]) * s < -1e-6: continue
            pts = poly([(x, y), p1, p2, (vx, vy)])
            bl = plen(pts)
            if bl > BMAX: continue
            bopts.append((pts, bl))
        if not bopts: continue
        for l in INNER:
            for xl in lines:
                # inner: from (xl, YB) monotone down to via
                if vy - abs(vx - xl) < YB - 1e-6: continue
                ipts = poly([(xl, YB), (xl, vy - abs(vx - xl)), (vx, vy)])
                isegs = [(l, *ipts[i], *ipts[i + 1], WF / 2) for i in range(len(ipts) - 1)]
                for pts, bl in bopts:
                    bsegs = [('B', *pts[i], *pts[i + 1], WF / 2) for i in range(len(pts) - 1)]
                    opts.append(dict(kind='bvia', layer=l, xB=r2(xl), segs=isegs + bsegs, vias=[(vx, vy)], blen=bl,
                                     ilen=plen(ipts)))
    return opts

ALL = []
stats = collections.Counter()
for net, info in NETS.items():
    for side, fn in (('U1', u1_options), ('U2', u2_options)):
        raw = fn(net, info)
        stats[(side, 'raw')] += len(raw)
        seen = set()
        for o in raw:
            key = (o['layer'], o.get('xA', o.get('xB')), tuple(o['vias']), tuple((s[0], s[1], s[2], s[3], s[4]) for s in o['segs']))
            if key in seen: continue
            seen.add(key)
            if not fixed_ok(net, [tuple(s) for s in o['segs']], o['vias']): continue
            o['net'] = net; o['side'] = side
            ALL.append(o)
            stats[(side, 'ok')] += 1
print(dict(stats))
# prune: per (net, side, layer, x at cut line) keep K options, preferring short B.Cu, then short inner, distinct via sites
K = int(sys.argv[1]) if len(sys.argv) > 1 else 2
grp = collections.defaultdict(list)
for o in ALL: grp[(o['net'], o['side'], o['layer'], o.get('xA', o.get('xB')))].append(o)
ALL = []
for k, v in grp.items():
    v.sort(key=lambda o: (len(o['vias']) and o['kind'] == 'newvip', o['blen'] + 0.3 * o['ilen']))
    used = set(); keep = []
    for o in v:
        vs = tuple(map(tuple, o['vias']))
        if vs in used: continue
        used.add(vs); keep.append(o)
        if len(keep) >= K: break
    ALL += keep
print('after prune K=%d:' % K, len(ALL), collections.Counter(o['side'] for o in ALL))
per = collections.Counter((o['net'], o['side']) for o in ALL)
bad = [(n, s) for n in NETS for s in ('U1', 'U2') if per[(n, s)] == 0]
print('nets/sides with no legal option:', bad)

# ---------------- pairwise conflicts (different nets, same side or cross-side) ----------------
# flatten primitives
SEG = []; SID = []; VIA = []; VID = []
LID = {'B': 0, 'I1': 1, 'I4': 2}
for i, o in enumerate(ALL):
    for s in o['segs']:
        SEG.append((LID[s[0]], s[1], s[2], s[3], s[4], s[5])); SID.append(i)
    for v in o['vias']:
        VIA.append(v); VID.append(i)
SEG = np.array(SEG, dtype=np.float64); SID = np.array(SID, dtype=np.int64)
VIA = np.array(VIA if VIA else np.zeros((0, 2)), dtype=np.float64); VID = np.array(VID, dtype=np.int64)
NETID = np.array([list(NETS).index(o['net']) for o in ALL], dtype=np.int64)

@njit(cache=True)
def _pseg(px, py, ax, ay, bx, by):
    dx = bx - ax; dy = by - ay; L2 = dx * dx + dy * dy
    t = 0.0
    if L2 > 0:
        t = ((px - ax) * dx + (py - ay) * dy) / L2
        t = min(1.0, max(0.0, t))
    ex = px - ax - t * dx; ey = py - ay - t * dy
    return math.sqrt(ex * ex + ey * ey)

@njit(cache=True)
def _cross(ax, ay, bx, by, cx, cy, dx, dy):
    d1 = (dx - cx) * (ay - cy) - (dy - cy) * (ax - cx)
    d2 = (dx - cx) * (by - cy) - (dy - cy) * (bx - cx)
    d3 = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
    d4 = (bx - ax) * (dy - ay) - (by - ay) * (dx - ax)
    return d1 * d2 < 0 and d3 * d4 < 0

@njit(cache=True)
def conflicts(SEG, SID, VIA, VID, NETID, CL, HC, VD, VDR):
    out = []
    n = SEG.shape[0]
    for a in range(n):
        ia = SID[a]
        la, ax, ay, bx, by, hwa = SEG[a]
        x0a = min(ax, bx); x1a = max(ax, bx); y0a = min(ay, by); y1a = max(ay, by)
        for b in range(a + 1, n):
            ib = SID[b]
            if NETID[ia] == NETID[ib] or SEG[b, 0] != la: continue
            lb, cx, cy, dx, dy, hwb = SEG[b]
            need = hwa + hwb + CL
            if min(cx, dx) > x1a + need or max(cx, dx) < x0a - need or min(cy, dy) > y1a + need or max(cy, dy) < y0a - need: continue
            if _cross(ax, ay, bx, by, cx, cy, dx, dy):
                out.append((ia, ib)); continue
            d = min(min(_pseg(ax, ay, cx, cy, dx, dy), _pseg(bx, by, cx, cy, dx, dy)), min(_pseg(cx, cy, ax, ay, bx, by), _pseg(dx, dy, ax, ay, bx, by)))
            if d < need - 1e-6: out.append((ia, ib))
    m = VIA.shape[0]
    vneed = max(VD / 2 + CL, VDR / 2 + HC)
    for a in range(m):
        ia = VID[a]; vx = VIA[a, 0]; vy = VIA[a, 1]
        for b in range(n):
            ib = SID[b]
            if NETID[ia] == NETID[ib]: continue
            if _pseg(vx, vy, SEG[b, 1], SEG[b, 2], SEG[b, 3], SEG[b, 4]) < SEG[b, 5] + vneed - 1e-6: out.append((ia, ib))
        for b in range(a + 1, m):
            ib = VID[b]
            if NETID[ia] == NETID[ib]: continue
            if math.hypot(vx - VIA[b, 0], vy - VIA[b, 1]) < max(VD + CL, VDR / 2 + HC + VD / 2) - 1e-6: out.append((ia, ib))
    return out

pairs = conflicts(SEG, SID, VIA, VID, NETID, CL, HC, VD, VDR)
pairs = sorted({(min(a, b), max(a, b)) for a, b in pairs})
print('options', len(ALL), 'conflict pairs', len(pairs))
for o in ALL:
    o['segs'] = [list(s) for s in o['segs']]; o['vias'] = [list(v) for v in o['vias']]
json.dump({'opts': ALL, 'conf': pairs, 'YA': YA, 'YB': YB}, open('opts.json', 'w'))
