"""v7: v6 + optional F.Cu for address/command/control nets (env FLAYER=1), with the In1 reference rule:
no In1 track centreline within RREF=0.3 mm of an F.Cu DDR segment (fixed copper and other options).
v6: v5 + explicit 2-slot B.Cu channels between BGA lands, slotted via rows outside the BGA edges,
inner-layer double channels between 0.35/0.15 VIPs, B.Cu limit = out of field + <=1.5 mm to the via.
v5: only vertical and +-45deg segments, strictly monotone in y (U1 -> U2), no horizontal segments.
usage: kpy_nb.sh gen5.py MODE K OUT.json
  MODE A = user's assumed capacity model (2 tracks between lands, 3 between vias) via virtual rules
  MODE B = real JLC rules (0.09 clr, 0.2 hole clr, 0.35/0.15 vias) with 0.076 mm escape tracks inside BGA fields
Generate per-net end options (U1 side, U2 side) with exact geometry, filter against fixed copper,
and compute pairwise conflicts between options of different nets.  Pure numpy (+numba for conflicts).

Every route: <=2 vias, monotone in y (except the local B.Cu stub inside the U2 field), F.Cu unused,
B.Cu only for <=3 mm escapes.  Output: opts.json
"""
import math, itertools, sys, collections
import numpy as np
from numba import njit
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

G = pg.read_json('geo.json')
for _k in ('pads', 'vias'):
    for _o in G[_k]: _o['x'], _o['y'] = round(_o['x'], 4), round(_o['y'], 4)
for _t in G['tracks']:
    for _c in ('x1', 'y1', 'x2', 'y2'): _t[_c] = round(_t[_c], 4)
NETS = pg.read_json('nets.json')
VIPOK = pg.read_json('../r3/vipok.json')

YA, YB = 112.0, 119.6            # cut lines (inner layers) bounding the order-model gap
MODE = sys.argv[1] if len(sys.argv) > 1 else 'B'
if MODE == 'A':   # virtual rules: 3 x 0.076 between vias on 0.8 mm grid, 2 between 0.35 lands
    WF = WO = 0.076; CL = 0.076; HC = 0.15; VD, VDR = 0.26, 0.10; FIXV = (0.26, 0.10)
else:             # real rules
    WF, WO = 0.076, 0.09; CL = 0.09; HC = 0.20; VD, VDR = 0.35, 0.15; FIXV = None
FY1, FY2 = 110.2, 121.0          # BGA field limits (U1 field y<FY1, U2 field y>FY2): WF inside, WO outside
BMAX = 3.0                       # max B.Cu escape length
INNER = ('I1', 'I4')
FLAYER = os.environ.get('FLAYER', '0') == '1'
RREF = 0.30                      # F.Cu DDR segment: no In1 track centreline within this distance (reference = In1 GND fill)
_DATA = ('DRAM_D', 'DRAM_DQM', 'DRAM_DQS')
def layers_for(net):
    if FLAYER and not net.startswith(_DATA) and not net.startswith('DRAM_CLK'):
        return INNER + ('F',)
    return INNER

def r2(v): return round(v, 3)

# ---------------- fixed obstacles ----------------
# circle: (layer|'*', x, y, r_cu, r_hole, net) ; seg: (layer, x1,y1,x2,y2, hw, net) ; rect: (layer,x0,y0,x1,y1,net)
circ, segs, rects = [], [], []
for v in G['vias']:
    d, dr = (FIXV if FIXV else (v['d'] if v['d'] else 0.4, v['drill']))
    circ.append(('*', v['x'], v['y'], d / 2, dr / 2, v['net']))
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
            if l == 'F' and sl == 'I1' and segseg((x1, y1, x2, y2), (sx1, sy1, sx2, sy2)) < RREF - 1e-6: return False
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

def mksegs(l, pts, wf=None):
    out = []
    for i in range(len(pts) - 1):
        (x1, y1), (x2, y2) = pts[i], pts[i + 1]
        cuts = [0.0, 1.0]
        for yb in (FY1, FY2):
            if (y1 - yb) * (y2 - yb) < 0: cuts.append((yb - y1) / (y2 - y1))
        cuts.sort()
        for a, b in zip(cuts, cuts[1:]):
            xa, ya, xb, yb_ = x1 + a * (x2 - x1), y1 + a * (y2 - y1), x1 + b * (x2 - x1), y1 + b * (y2 - y1)
            ym = (ya + yb_) / 2
            w = (wf or WF) if (ym < FY1 or ym > FY2) else WO
            out.append((l, r2(xa), r2(ya), r2(xb), r2(yb_), w / 2))
    return out

def dirs_ok(pts):
    """only vertical or 45deg, strictly progressing in +y"""
    for i in range(len(pts) - 1):
        dx, dy = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
        if dy <= 1e-6: return False
        if abs(dx) > 1e-6 and abs(abs(dx) - dy) > 1e-3: return False
    return True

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


U1EDGE, U2N, U2S = 109.6, 122.2, 127.0        # escape-edge ball rows (U1 bottom row; U2 north group top; U2 south group top)
POST = 1.5                                     # max B.Cu length outside the ball field (to/from the via)
VIPAT = {(round(v['x'], 2), round(v['y'], 2)) for v in G['vias']}
SLOT = {False: (0.09, 0.09), True: (0.083, 0.076)}   # (offset from channel centre, track width): plain lands / next to a VIP

def chan_slots(xc, ys_between):
    """slot offsets for the channel at x=xc crossing ball rows ys_between: 2 slots (+-off) with the matching width"""
    vip = any((round(xc + d, 2), round(yb, 2)) in VIPAT for d in (-0.4, 0.4) for yb in ys_between)
    off, w = SLOT[vip]
    return [(r2(xc - off), w), (r2(xc + off), w), (r2(xc), 0.09)]

INNER_OFFS = (-0.083, 0.0, 0.083)

def u1_options(net, info):
    """U1 end: ball -> ... -> (xA, YA). vertical/45 only, strictly increasing y."""
    num, x, y, vip = info['U1']
    opts = []
    can_vip = vip or VIPOK.get('U1:' + net, False)
    def add(kind, l, pts, vv):
        if not dirs_ok(pts): return
        opts.append(dict(kind=kind, layer=l, xA=r2(pts[-1][0]), segs=mksegs(l, pts), vias=vv, blen=0.0, ilen=plen(pts), slot=None))
    if can_vip:
        kind = 'vip' if vip else 'newvip'; vv = [] if vip else [(x, y)]
        for l in layers_for(net):
            for k in range(-5, 6):
                for o in INNER_OFFS:
                    add(kind, l, path45((x, y), r2(x + 0.4 * k + o), YA), vv)
            for sgn in (-1, 1):
                for o1 in (-0.083, 0.0, 0.083):
                    x1 = r2(x + sgn * 0.4 + o1)
                    for yh in [r2(y + 0.4 + 0.8 * k) for k in range(0, 6) if y + 0.4 + 0.8 * k < 110.0]:
                        for jj in range(1, 6):
                            for o in (-0.083, 0.0, 0.083):
                                xl = r2(x1 + sgn * 0.8 * jj + o); d = abs(xl - x1)
                                if yh + d > YA or y + abs(x1 - x) > yh: continue
                                add(kind, l, poly([(x, y), (x1, y + abs(x1 - x)), (x1, yh), (xl, yh + d), (xl, YA)]), vv)
    # threaded B.Cu escape: ball -> 45 -> channel slot -> vertical out of the field -> 45 -> via in a via row -> inner
    row = int(round((U1EDGE - y) / 0.8)) + 1
    if row <= 4:
        ys_between = [y + 0.8 * k for k in range(1, row)]
        chans = [(x, None)] + [(x + c, 1) for c in (-0.4, 0.4)]
        for xc, isch in chans:
            slots = chan_slots(xc, ys_between) if isch else [(r2(x), 0.09)]
            for xs, w in slots:
                y1 = y + abs(xs - x)
                yexit = U1EDGE + 0.175
                for yv in (110.2, 110.6, 111.0, 111.4, 111.8, 112.0):
                    for dv in (-1.2, -0.8, -0.4, 0.0, 0.4, 0.8, 1.2):
                        vx = r2(xs + dv)
                        ye = yv - abs(dv)
                        if ye < max(y1, yexit) - 1e-6: continue
                        bpts = poly([(x, y), (xs, y1), (xs, ye), (vx, yv)])
                        if not dirs_ok(bpts): continue
                        post = (ye - yexit) + abs(dv) * math.sqrt(2)
                        if post > POST + 1e-6 and plen(bpts) > BMAX + 1e-6: continue   # new rule OR old 3 mm rule
                        for l in layers_for(net):
                            ipts = [(vx, yv), (vx, YA)]
                            segs = mksegs('B', bpts, w) + mksegs(l, ipts)
                            opts.append(dict(kind='bvia', layer=l, xA=vx, segs=segs, vias=[(vx, yv)], blen=plen(bpts),
                                             ilen=plen(ipts), slot=(round(xs, 3), w)))
    return opts

def u2_options(net, info):
    """U2 end: (xB, YB) -> ... -> ball. vertical/45 only, strictly increasing y."""
    num, x, y, vip = info['U2']
    opts = []
    can_vip = vip or VIPOK.get('U2:' + net, False)
    lines = sorted({r2(x + 0.4 * k + o) for k in range(-5, 6) for o in INNER_OFFS})
    if can_vip:
        for l in layers_for(net):
            for xl in lines:
                if y - abs(x - xl) < YB: continue
                pts = poly([(xl, YB), (xl, y - abs(x - xl)), (x, y)])
                if not dirs_ok(pts): continue
                opts.append(dict(kind='vip' if vip else 'newvip', layer=l, xB=r2(xl), segs=mksegs(l, pts),
                                 vias=[] if vip else [(x, y)], blen=0.0, ilen=plen(pts), slot=None))
    north = y < 125.0
    edge = U2N if north else U2S
    row = int(round((y - edge) / 0.8)) + 1
    if row > 4: return opts
    yent = edge - 0.175                       # field entry
    vrows = (120.6, 121.0, 121.4) if north else (124.6, 125.0, 125.4, 125.8, 126.2)
    ys_between = [y - 0.8 * k for k in range(1, row)]
    chans = [(x, None)] + [(x + c, 1) for c in (-0.4, 0.4)]
    for xc, isch in chans:
        slots = chan_slots(xc, ys_between) if isch else [(r2(x), 0.09)]
        for xs, w in slots:
            y1 = y - abs(xs - x)                # where the 45 into the ball starts
            for yv in vrows:
                for dv in (-0.8, -0.4, 0.0, 0.4, 0.8):
                    vx = r2(xs + dv)
                    ye = yv + abs(dv)
                    if ye > min(y1, yent) + 1e-6: continue
                    bpts = poly([(vx, yv), (xs, ye), (xs, y1), (x, y)])
                    if not dirs_ok(bpts): continue
                    pre = abs(dv) * math.sqrt(2) + (yent - ye)
                    if pre > POST + 1e-6 and plen(bpts) > BMAX + 1e-6: continue
                    for l in layers_for(net):
                        for xl in sorted({r2(vx + 0.4 * k + o) for k in range(-1, 2) for o in (-0.083, 0.0, 0.083)}):
                            if yv - abs(vx - xl) < YB - 1e-6: continue
                            ipts = poly([(xl, YB), (xl, yv - abs(vx - xl)), (vx, yv)])
                            if not dirs_ok(ipts): continue
                            opts.append(dict(kind='bvia', layer=l, xB=r2(xl), segs=mksegs(l, ipts) + mksegs('B', bpts, w),
                                             vias=[(vx, yv)], blen=plen(bpts), ilen=plen(ipts), slot=(round(xs, 3), w)))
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
K = int(sys.argv[2]) if len(sys.argv) > 2 else 2
grp = collections.defaultdict(list)
for o in ALL: grp[(o['net'], o['side'], o['layer'], o.get('xA', o.get('xB')), tuple(o['slot']) if o.get('slot') else None)].append(o)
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
LID = {'B': 0, 'I1': 1, 'I4': 2, 'F': 3}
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
def conflicts(SEG, SID, VIA, VID, NETID, CL, HC, VD, VDR, RREF):
    out = []
    n = SEG.shape[0]
    for a in range(n):
        ia = SID[a]
        la, ax, ay, bx, by, hwa = SEG[a]
        x0a = min(ax, bx); x1a = max(ax, bx); y0a = min(ay, by); y1a = max(ay, by)
        for b in range(a + 1, n):
            ib = SID[b]
            if NETID[ia] == NETID[ib]: continue
            if SEG[b, 0] != la:
                lb2 = SEG[b, 0]
                if (la == 3 and lb2 == 1) or (la == 1 and lb2 == 3):
                    cx, cy, dx, dy = SEG[b, 1], SEG[b, 2], SEG[b, 3], SEG[b, 4]
                    if min(cx, dx) > x1a + RREF or max(cx, dx) < x0a - RREF or min(cy, dy) > y1a + RREF or max(cy, dy) < y0a - RREF: continue
                    if _cross(ax, ay, bx, by, cx, cy, dx, dy): out.append((ia, ib)); continue
                    d = min(min(_pseg(ax, ay, cx, cy, dx, dy), _pseg(bx, by, cx, cy, dx, dy)), min(_pseg(cx, cy, ax, ay, bx, by), _pseg(dx, dy, ax, ay, bx, by)))
                    if d < RREF - 1e-6: out.append((ia, ib))
                continue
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

pairs = conflicts(SEG, SID, VIA, VID, NETID, CL, HC, VD, VDR, RREF)
pairs = sorted({(min(a, b), max(a, b)) for a, b in pairs})
print('options', len(ALL), 'conflict pairs', len(pairs))
for o in ALL:
    o['segs'] = [list(s) for s in o['segs']]; o['vias'] = [list(v) for v in o['vias']]
pg.write_json(sys.argv[3] if len(sys.argv) > 3 else 'opts7.json', {'opts': ALL, 'conf': pairs, 'YA': YA, 'YB': YB, 'mode': MODE})
