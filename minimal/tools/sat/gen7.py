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
import math, sys, collections
import satio as pg
from satgen import (BMAX, FY1, FY2, INNER, YA, YB, dirs_ok, FixedCopper, load_inputs, option_conflicts, path45, plen,
                    poly, r2, rules)

G, NETS, VIPOK = load_inputs(round4=True)

MODE = sys.argv[1] if len(sys.argv) > 1 else 'B'
WF, WO, CL, HC, VD, VDR, FIXV = rules(MODE)
import os
FLAYER = os.environ.get('FLAYER', '0') == '1'
RREF = 0.30                      # F.Cu DDR segment: no In1 track centreline within this distance (reference = In1 GND fill)
_DATA = ('DRAM_D', 'DRAM_DQM', 'DRAM_DQS')
def layers_for(net):
    if FLAYER and not net.startswith(_DATA) and not net.startswith('DRAM_CLK'):
        return INNER + ('F',)
    return INNER

# ---------------- fixed obstacles (FixedCopper, satgen.py) ----------------
fixed_ok = FixedCopper(G, CL, HC, VD, VDR, FIXV, rref=RREF).ok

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
pairs = option_conflicts(ALL, NETS, CL, HC, VD, VDR, RREF)
print('options', len(ALL), 'conflict pairs', len(pairs))
for o in ALL:
    o['segs'] = [list(s) for s in o['segs']]; o['vias'] = [list(v) for v in o['vias']]
pg.write_json(sys.argv[3] if len(sys.argv) > 3 else 'opts7.json', {'opts': ALL, 'conf': pairs, 'YA': YA, 'YB': YB, 'mode': MODE})
