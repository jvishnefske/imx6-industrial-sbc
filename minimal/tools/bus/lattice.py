"""Exact lattice feasibility tables for the DDR U1<->U2 region.

Lattice: x = X0 + 0.1*i, y = Y0 + 0.1*r.  A route is one node per row (monotone in y); each row step is
vertical (D=0) or 45 deg (D=+-1).  Every candidate segment (layer, r, i, D) and every via node (r, i) is checked
against the real fixed copper with exact clearances (shapely), so a solution built from allowed pieces is DRC-clean
against fixed copper by construction.  Net-to-net spacing is handled in the solver with exact lattice rules.

usage: kpy_geo.sh lattice.py brd.json nets.json out.json
  brd.json  : dump of the board (pads, vias, tracks) from dumpboard.py
  nets.json : U1/U2 ball terminals per DDR net (minimal/tools/sat/data/nets.json)
"""
import sys, math, collections, os
import numpy as np
import shapely
from shapely import STRtree
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

X0, Y0, STEP = 94.0, 104.8, 0.1
NX, NR = 171, 239                     # x 94.0..111.0, y 104.8..128.6
LAYERS = ['B', 'I1', 'I4'] + (['F'] if os.environ.get('FCU') else [])   # F.Cu only as the FCU concession
F_REF = 0.3                           # F.Cu centreline >= 0.3 mm from any In1 track centreline (reference rule)
LMAP = {'L1_TOP_SIG': 'F', 'L2_SIG_GNDFILL': 'I1', 'L5_SIG_GNDFILL': 'I4', 'L6_BOT_SIG': 'B',
        'F.Cu': 'F', 'In1.Cu': 'I1', 'In4.Cu': 'I4', 'B.Cu': 'B'}
CLR, HOLE_CLR, H2H = 0.09, 0.2, 0.1
VIA_D, VIA_DRILL = 0.35, 0.15
U1_FIELD_END, U2_FIELD_START = 111.2, 121.2   # 0.076 mm tracks inside the fan-out fields, 0.1 mm in the gap
W_FIELD, W_GAP = 0.076, 0.1
GAP_Y0, GAP_Y1, BAND = 111.2, 121.2, 0.5    # coarse gap bands (fine 0.1 rows only inside the fields)


def width_at(y0, y1):
    lo, hi = min(y0, y1), max(y0, y1)
    return W_FIELD if (hi <= U1_FIELD_END + 1e-9 or lo >= U2_FIELD_START - 1e-9) else W_GAP


# FREE_NETS (env, comma, short names): only these DDR nets are rerouted; all other DDR copper stays as fixed copper.
FREE = {t if t.startswith('DRAM_') else 'DRAM_' + t for t in os.environ.get('FREE_NETS', '').split(',') if t} or None


def isfree(n):
    return FREE is None or n.split('/')[-1] in FREE


def isddr(n):
    return 'DRAM_' in n and 'VREF' not in n and 'ZQ' not in n


def short(n):
    return n.split('/')[-1]


def main(brd_p, nets_p, out_p):
    brd = pg.read_json(brd_p)
    nets = pg.read_json(nets_p)
    ddr = set(nets)
    # fixed DDR copper kept: F.Cu stubs to terminators, and the U2 VIPs those stubs land on
    keep_ddr_vias = []
    for t in brd['tracks']:
        if isddr(t['net']) and LMAP.get(t['l']) == 'F':
            for v in brd['vias']:
                if v['net'] == t['net'] and any(abs(v['x'] - x) < 1e-3 and abs(v['y'] - y) < 1e-3
                                                for x, y in ((t['x1'], t['y1']), (t['x2'], t['y2']))):
                    keep_ddr_vias.append(v)
    keep_ids = {(v['net'], v['x'], v['y']) for v in keep_ddr_vias}

    cop = {l: [] for l in ('F', 'B', 'I1', 'I4')}   # (geom, net, clearance)
    holes = []                                       # (geom, net)
    def add_cu(l, g, net):
        c = 0.1 if 'VREF' in net else CLR
        cop[l].append((g, short(net), c))
    for p in brd['pads']:
        net = p['net'] or '?'
        if p['shape'] == 0 or (abs(p['w'] - p['h']) < 1e-6 and p['shape'] in (0,)):
            g = shapely.Point(p['x'], p['y']).buffer(p['w'] / 2, quad_segs=16)
        else:
            w, h = p['w'], p['h']
            g = shapely.box(-w / 2, -h / 2, w / 2, h / 2)
            g = shapely.affinity.rotate(g, -p.get('rot', 0), origin=(0, 0))
            g = shapely.affinity.translate(g, p['x'], p['y'])
        if p['ref'] in ('U1', 'U2'):
            g = shapely.Point(p['x'], p['y']).buffer(p['w'] / 2, quad_segs=16)
        for l in p['lay']:
            if l in cop:
                add_cu(l, g, net)
        if p.get('drill', 0) > 0:
            holes.append((shapely.Point(p['x'], p['y']).buffer(p['drill'] / 2), short(net)))
    for v in brd['vias']:
        if isddr(v['net']) and isfree(v['net']) and (v['net'], v['x'], v['y']) not in keep_ids:
            continue                                  # DDR signal vias are rerouted
        g = shapely.Point(v['x'], v['y']).buffer(v['d'] / 2, quad_segs=16)
        for l in cop:
            add_cu(l, g, v['net'])
        holes.append((shapely.Point(v['x'], v['y']).buffer(v['drill'] / 2, quad_segs=16), short(v['net'])))
    for t in brd['tracks']:
        l = LMAP.get(t['l'])
        if l is None:
            continue
        if isddr(t['net']) and l != 'F' and isfree(t['net']):
            continue                                  # rerouted
        g = shapely.LineString([(t['x1'], t['y1']), (t['x2'], t['y2'])]).buffer(t['w'] / 2, quad_segs=8)
        add_cu(l, g, t['net'])
        # REF_KEEP (env, mm): In1 tracks of other nets stay this far from DDR F.Cu terminator stubs (reference rule)
        # REF_KEEP_B (env, mm): free nets routed on B.Cu stay this far from fixed In4 tracks (B.Cu reference = In4 fill)
        if l == 'I4' and float(os.environ.get('REF_KEEP_B', '0')) > 0:
            add_cu('B', shapely.LineString([(t['x1'], t['y1']), (t['x2'], t['y2'])]).buffer(
                float(os.environ['REF_KEEP_B']) - CLR, quad_segs=8), t['net'])
        if l == 'F' and isddr(t['net']) and float(os.environ.get('REF_KEEP', '0')) > 0:
            add_cu('I1', shapely.LineString([(t['x1'], t['y1']), (t['x2'], t['y2'])]).buffer(
                float(os.environ['REF_KEEP']) - CLR, quad_segs=8), t['net'])

    # buffered obstacle trees
    trees = {}
    for l, items in cop.items():
        geoms = [g.buffer(c, quad_segs=8) for g, n, c in items]
        trees[l] = (STRtree(geoms), [n for g, n, c in items])
    hole_buf = [g.buffer(HOLE_CLR, quad_segs=8) for g, n in holes]
    htree = STRtree(hole_buf); hnets = [n for g, n in holes]
    hole_raw = STRtree([g for g, n in holes])

    # F.Cu route-only keep-outs: In1 track centrelines (reference rule) and top-side courtyards
    fref = [shapely.LineString([(t['x1'], t['y1']), (t['x2'], t['y2'])]).buffer(F_REF - 1e-6, quad_segs=8)
            for t in brd['tracks'] if LMAP.get(t['l']) == 'I1' and not (isddr(t['net']) and isfree(t['net']))]
    for c in brd.get('crtyd_F', []):
        fref.append(shapely.Polygon(c))
    freft = STRtree(fref) if fref else None
    xs = X0 + STEP * np.arange(NX); ys = Y0 + STEP * np.arange(NR)
    seg = {}            # key "l,r,i,D" -> sorted conflict nets ('*' = foreign fixed copper)
    nfree = 0
    for l in LAYERS:
        tree, tnets = trees[l]
        geoms, keys = [], []
        for r in range(NR - 1):
            for i in range(NX):
                for D in (-1, 0, 1):
                    j = i + D
                    if j < 0 or j >= NX:
                        continue
                    w = width_at(ys[r], ys[r + 1])
                    geoms.append(shapely.LineString([(xs[i], ys[r]), (xs[j], ys[r + 1])]).buffer(w / 2, quad_segs=6))
                    keys.append((r, i, D))
        geoms = np.array(geoms, dtype=object)
        conf = collections.defaultdict(set)
        a, b = tree.query(geoms, predicate='intersects')
        for ai, bi in zip(a, b):
            conf[ai].add(tnets[bi])
        a, b = htree.query(geoms, predicate='intersects')
        for ai, bi in zip(a, b):
            conf[ai].add(hnets[bi])
        if l == 'F' and freft is not None:
            cl = np.array([shapely.LineString([(xs[i], ys[r]), (xs[i + D], ys[r + 1])]) for (r, i, D) in keys], dtype=object)
            a, b = freft.query(cl, predicate='intersects')
            for ai in a:
                conf[ai].add('*')
        for k, (r, i, D) in enumerate(keys):
            c = conf.get(k)
            if c:
                seg[f'{l},{r},{i},{D}'] = sorted(c)
            else:
                nfree += 1
        print(l, 'segments', len(keys), 'blocked', sum(1 for k in range(len(keys)) if conf.get(k)), file=sys.stderr)

    # via nodes: pad 0.35 on all copper layers, hole 0.15
    vconf = {}
    pts, keys = [], []
    for r in range(NR):
        for i in range(NX):
            pts.append((xs[i], ys[r])); keys.append((r, i))
    P = shapely.points(np.array(pts))
    pad = shapely.buffer(P, VIA_D / 2, quad_segs=8)
    hole_cu = shapely.buffer(P, VIA_DRILL / 2 + HOLE_CLR, quad_segs=8)     # our hole vs others' copper
    hole_h = shapely.buffer(P, VIA_DRILL / 2 + H2H, quad_segs=8)           # hole to hole
    conf = collections.defaultdict(set)
    for l in ('F', 'B', 'I1', 'I4'):
        tree, tnets = trees[l]
        for a, b in [tree.query(pad, predicate='intersects')]:
            for ai, bi in zip(a, b):
                conf[ai].add(tnets[bi])
        raw = STRtree([g for g, n, c in cop[l]]); rn = [n for g, n, c in cop[l]]
        a, b = raw.query(hole_cu, predicate='intersects')
        for ai, bi in zip(a, b):
            conf[ai].add(rn[bi])
    a, b = htree.query(pad, predicate='intersects')
    for ai, bi in zip(a, b):
        conf[ai].add(hnets[bi])
    a, b = hole_raw.query(hole_h, predicate='intersects')
    for ai, bi in zip(a, b):
        conf[ai].add(hnets[bi])
    for k, (r, i) in enumerate(keys):
        if conf.get(k):
            vconf[f'{r},{i}'] = sorted(conf[k])
    print('via nodes', len(keys), 'blocked', len(vconf), file=sys.stderr)

    # coarse gap bands: rows y = GAP_Y0 + 0.5*k; inside a band a route is 45 deg first then vertical
    # (|dX| <= 5 lattice units), layer I1/I4 only, width 0.1.  Table: allowed (layer, k, Xs, dX).
    band = {}
    nb = int(round((GAP_Y1 - GAP_Y0) / BAND))
    for l in [x for x in os.environ.get('BAND_LAYERS', 'I1,I4').split(',') if x]:   # BAND_LAYERS=B,I1,I4 enables B.Cu in the gap
        tree, tnets = trees[l]
        geoms, keys, cls = [], [], []
        for k in range(nb):
            ya = GAP_Y0 + BAND * k; yb = ya + BAND
            for i in range(NX):
                for dX in range(-5, 6):
                    j = i + dX
                    if j < 0 or j >= NX:
                        continue
                    xa, xb = xs[i], xs[j]
                    pts = [(xa, ya), (xb, ya + abs(dX) * STEP), (xb, yb)]
                    if dX == 0:
                        pts = [(xa, ya), (xa, yb)]
                    geoms.append(shapely.LineString(pts).buffer(W_GAP / 2, quad_segs=6))
                    keys.append((k, i, dX)); cls.append(shapely.LineString(pts))
        geoms = np.array(geoms, dtype=object)
        conf = collections.defaultdict(set)
        for tr, nn in ((tree, tnets), (htree, hnets)):
            a, b = tr.query(geoms, predicate='intersects')
            for ai, bi in zip(a, b):
                conf[ai].add(nn[bi])
        if l == 'F' and freft is not None:
            a, b = freft.query(np.array(cls, dtype=object), predicate='intersects')
            for ai in a:
                conf[ai].add('*')
        for q, (k, i, dX) in enumerate(keys):
            if conf.get(q):
                band[f'{l},{k},{i},{dX}'] = sorted(conf[q])
        print(l, 'band paths', len(keys), 'blocked', sum(1 for q in range(len(keys)) if conf.get(q)), file=sys.stderr)

    term = {}
    for n, t in nets.items():
        (b1, x1, y1, _), (b2, x2, y2, _) = t['U1'], t['U2']
        term[n] = dict(i1=int(round((x1 - X0) / STEP)), r1=int(round((y1 - Y0) / STEP)),
                       i2=int(round((x2 - X0) / STEP)), r2=int(round((y2 - Y0) / STEP)), b1=b1, b2=b2)
    fixed_vip = {}
    for v in keep_ddr_vias:
        n = short(v['net'])
        fixed_vip.setdefault(n, []).append([int(round((v['x'] - X0) / STEP)), int(round((v['y'] - Y0) / STEP))])
    pg.write_json(out_p, {'X0': X0, 'Y0': Y0, 'STEP': STEP, 'NX': NX, 'NR': NR, 'layers': LAYERS,
                          'band_layers': [x for x in os.environ.get('BAND_LAYERS', 'I1,I4').split(',') if x],
                          'U1_FIELD_END': U1_FIELD_END, 'U2_FIELD_START': U2_FIELD_START, 'GAP_Y0': GAP_Y0, 'GAP_Y1': GAP_Y1,
                          'BAND': BAND, 'band': band, 'seg': seg, 'via': vconf, 'term': term, 'fixed_vip': fixed_vip})
    print('fixed DDR VIPs', fixed_vip, file=sys.stderr)


if __name__ == '__main__':
    main(*sys.argv[1:4])
