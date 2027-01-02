"""v5: only vertical and +-45deg segments, strictly monotone in y (U1 -> U2), no horizontal segments.
usage: kpy_nb.sh gen5.py MODE K OUT.json
  MODE A = user's assumed capacity model (2 tracks between lands, 3 between vias) via virtual rules
  MODE B = real JLC rules (0.09 clr, 0.2 hole clr, 0.35/0.15 vias) with 0.076 mm escape tracks inside BGA fields
Generate per-net end options (U1 side, U2 side) with exact geometry, filter against fixed copper,
and compute pairwise conflicts between options of different nets.  Pure numpy (+numba for conflicts).

Every route: <=2 vias, monotone in y (except the local B.Cu stub inside the U2 field), F.Cu unused,
B.Cu only for <=3 mm escapes.  Output: opts.json
"""
import sys, collections
import satio as pg
from satgen import (BMAX, FY1, FY2, INNER, YA, YB, dirs_ok, FixedCopper, load_inputs, option_conflicts, path45, plen,
                    poly, r2, rules)

G, NETS, VIPOK = load_inputs(round4=False)

MODE = sys.argv[1] if len(sys.argv) > 1 else 'B'
WF, WO, CL, HC, VD, VDR, FIXV = rules(MODE)

# ---------------- fixed obstacles (FixedCopper, satgen.py) ----------------
fixed_ok = FixedCopper(G, CL, HC, VD, VDR, FIXV).ok

def mksegs(l, pts):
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
            w = WF if (ym < FY1 or ym > FY2) else WO
            out.append((l, r2(xa), r2(ya), r2(xb), r2(yb_), w / 2))
    return out

U1BALLS = {(round(p['x'], 2), round(p['y'], 2)) for p in G['pads'] if p['ref'] == 'U1'}
U2BALLS = {(round(p['x'], 2), round(p['y'], 2)) for p in G['pads'] if p['ref'] == 'U2'}
VIAS_AT = {(round(v['x'], 2), round(v['y'], 2)) for v in G['vias']}

def u1_options(net, info):
    """U1 end: ball (x,y) -> ... -> (xA, YA) on an inner layer. Segments vertical/45deg only, y strictly increasing."""
    num, x, y, vip = info['U1']
    opts = []
    can_vip = vip or VIPOK.get('U1:' + net, False)
    offs = (-0.1, 0.0, 0.1)
    def add(kind, l, pts, vias, blen_pts=None, inner_pts=None):
        if not dirs_ok(pts): return
        segs = []
        if blen_pts:
            segs += mksegs('B', blen_pts)
        segs += mksegs(l, inner_pts if inner_pts is not None else pts)
        opts.append(dict(kind=kind, layer=l, xA=r2(pts[-1][0]), segs=segs, vias=vias,
                         blen=plen(blen_pts) if blen_pts else 0.0, ilen=plen(inner_pts if inner_pts is not None else pts)))
    if can_vip:
        kind = 'vip' if vip else 'newvip'; vv = [] if vip else [(x, y)]
        for l in INNER:
            # single diagonal: 45deg from the ball (threading between balls/vias), then vertical to YA
            for k in range(-5, 6):
                for o in offs:
                    xl = r2(x + 0.4 * k + o)
                    add(kind, l, path45((x, y), xl, YA), vv)
            # double diagonal: 45 -> vertical down a channel -> 45 (replaces the old horizontal lateral run) -> vertical
            for sgn in (-1, 1):
                x1 = r2(x + sgn * 0.4)
                for yh in [r2(y + 0.4 + 0.8 * k) for k in range(0, 6) if y + 0.4 + 0.8 * k < 110.0]:
                    for jj in range(1, 6):
                        for o in offs:
                            xl = r2(x1 + sgn * (0.8 * jj + o))
                            d = abs(xl - x1)
                            if yh + d > YA: continue
                            add(kind, l, poly([(x, y), (x1, y + 0.4), (x1, yh), (xl, yh + d), (xl, YA)]), vv)
    # B.Cu escape (45 / vertical / 45) to a new via, then vertical on the inner layer to YA
    for c in (-0.4, 0.0, 0.4):
        for o in (-0.09, 0.0, 0.09):
            xl = r2(x + c + o)
            for yv in (110.4, 111.2, 112.0):
                for dv in (-1.2, -0.8, -0.4, 0.0, 0.4, 0.8, 1.2):
                    vx = r2(xl + dv)
                    p1 = (xl, y + abs(xl - x)); p2 = (xl, yv - abs(vx - xl))
                    if p2[1] < p1[1] - 1e-6: continue
                    bpts = poly([(x, y), p1, p2, (vx, yv)])
                    if not dirs_ok(bpts) or plen(bpts) > BMAX: continue
                    for l in INNER:
                        ipts = [(vx, yv), (vx, YA)] if yv < YA - 1e-6 else None
                        segs = mksegs('B', bpts) + (mksegs(l, ipts) if ipts else [])
                        opts.append(dict(kind='bvia', layer=l, xA=vx, segs=segs, vias=[(vx, yv)], blen=plen(bpts),
                                         ilen=plen(ipts) if ipts else 0.0))
    return opts

def u2_options(net, info):
    """U2 end: (xB, YB) -> ... -> ball (x,y). Vertical/45deg only, y strictly increasing (no back-up stubs)."""
    num, x, y, vip = info['U2']
    opts = []
    can_vip = vip or VIPOK.get('U2:' + net, False)
    lines = [r2(x + c + o) for c in [0.4 * k for k in range(-5, 6)] for o in (-0.1, 0.0, 0.1)]
    if can_vip:
        for l in INNER:
            for xl in lines:
                if y - abs(x - xl) < YB: continue
                pts = poly([(xl, YB), (xl, y - abs(x - xl)), (x, y)])
                if not dirs_ok(pts): continue
                opts.append(dict(kind='vip' if vip else 'newvip', layer=l, xB=r2(xl), segs=mksegs(l, pts),
                                 vias=[] if vip else [(x, y)], blen=0.0, ilen=plen(pts)))
    # via sites strictly north of the ball (via -> ball on B.Cu goes south = toward U2, never back)
    sites = [(r2(x + d), vy) for vy in (120.6, 121.4, 124.6, 125.4, 126.2) for d in (-0.8, -0.4, 0.0, 0.4, 0.8) if vy < y - 1e-6]
    for (vx, vy) in sites:
        bopts = []
        has_between = any(vy < by < y and abs(bx - x) < 0.01 for (bx, by) in U2BALLS)
        blines = [r2(x + c + o) for c in (-0.4, 0.4) for o in (-0.09, 0.0, 0.09)] + ([] if has_between else [r2(x)])
        for xl in blines:
            p2 = (xl, vy + abs(vx - xl)); p1 = (xl, y - abs(xl - x))
            if p1[1] < p2[1] - 1e-6: continue
            pts = poly([(vx, vy), p2, p1, (x, y)])
            if not dirs_ok(pts) or plen(pts) > BMAX: continue
            bopts.append(pts)
        if not bopts: continue
        for l in INNER:
            for xl in lines:
                if vy - abs(vx - xl) < YB - 1e-6: continue
                ipts = poly([(xl, YB), (xl, vy - abs(vx - xl)), (vx, vy)])
                if not dirs_ok(ipts): continue
                for bp in bopts:
                    opts.append(dict(kind='bvia', layer=l, xB=r2(xl), segs=mksegs(l, ipts) + mksegs('B', bp), vias=[(vx, vy)],
                                     blen=plen(bp), ilen=plen(ipts)))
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
pg.write_json(sys.argv[3] if len(sys.argv) > 3 else 'opts5.json', {'opts': ALL, 'conf': pairs, 'YA': YA, 'YB': YB, 'mode': MODE})
