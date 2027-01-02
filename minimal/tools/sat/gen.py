"""Generate per-net end options (U1 side, U2 side) with exact geometry, filter against fixed copper,
and compute pairwise conflicts between options of different nets.  Pure numpy (+numba for conflicts).

Every route: <=2 vias, monotone in y (except the local B.Cu stub inside the U2 field), F.Cu unused,
B.Cu only for <=3 mm escapes.  Output: opts.json
"""
import sys, collections
import satio as pg
from satgen import (BMAX, INNER, YA, YB, FixedCopper, lines_around, load_inputs, option_conflicts, path45, plen,
                    poly, r2)

G, NETS, VIPOK = load_inputs(round4=False)

WF = 0.09                        # escape / field track width
CL = 0.09                        # copper clearance (net class)
HC = 0.20                        # hole clearance
VD, VDR = 0.35, 0.15             # new via / VIP

# ---------------- fixed obstacles (FixedCopper, satgen.py) ----------------
fixed_ok = FixedCopper(G, CL, HC, VD, VDR, None).ok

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
pairs = option_conflicts(ALL, NETS, CL, HC, VD, VDR)
print('options', len(ALL), 'conflict pairs', len(pairs))
for o in ALL:
    o['segs'] = [list(s) for s in o['segs']]; o['vias'] = [list(v) for v in o['vias']]
pg.write_json('opts.json', {'opts': ALL, 'conf': pairs, 'YA': YA, 'YB': YB})
