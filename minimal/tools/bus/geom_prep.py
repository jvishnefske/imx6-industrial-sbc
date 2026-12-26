"""Continuous bounds for the LP geometry optimizer (run with kpy_geo.sh).

For each routed net and step j (node j -> j+1 on one layer) of a lattice solution, find the widest centre-line
interval [lo, hi] (containing the lattice path) such that the swept box [lo,hi] x [y_j, y_j+1] buffered by half
the track width is clear of foreign copper (+clearance) and holes (+hole clearance).  Any vertical/45 deg path
whose x stays in [lo,hi] over the step is then clear: the bound is exact and linear.
Via nodes: the continuous x-interval (at y_j) where a 0.35/0.15 via fits.

usage: kpy_geo.sh geom_prep.py brd.json nets.json sol.json bounds.json
"""
import json, sys, math
import numpy as np
import shapely
from shapely import STRtree
sys.path.insert(0, __import__('os').path.dirname(__file__))
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__file__), '..'))
import lattice as LT
import pathguard as pg

BRD_P, NETS_P, SOL_P, OUT_P = (pg.path(x) for x in sys.argv[1:5])
brd = pg.read_json(BRD_P); nets = pg.read_json(NETS_P); sol = pg.read_json(SOL_P)
ys = sol['ys']
# rebuild the obstacle sets exactly as lattice.py does (same rules), keeping geometry for interval queries
cop = {l: [] for l in ('F', 'B', 'I1', 'I4')}; holes = []
keep = set()
for t in brd['tracks']:
    if LT.isddr(t['net']) and LT.LMAP.get(t['l']) == 'F':
        for v in brd['vias']:
            if v['net'] == t['net'] and any(abs(v['x'] - x) < 1e-3 and abs(v['y'] - y) < 1e-3
                                            for x, y in ((t['x1'], t['y1']), (t['x2'], t['y2']))):
                keep.add((v['net'], v['x'], v['y']))
def add(l, g, net):
    cop[l].append((g, LT.short(net), 0.1 if 'VREF' in net else LT.CLR))
for p in brd['pads']:
    net = p['net'] or '?'
    if p['ref'] in ('U1', 'U2') or p['shape'] == 0:
        g = shapely.Point(p['x'], p['y']).buffer(p['w'] / 2, quad_segs=16)
    else:
        w, h = p['w'], p['h']
        g = shapely.affinity.translate(shapely.affinity.rotate(shapely.box(-w / 2, -h / 2, w / 2, h / 2),
                                                               -p.get('rot', 0), origin=(0, 0)), p['x'], p['y'])
    for l in p['lay']:
        if l in cop:
            add(l, g, net)
    if p.get('drill', 0) > 0:
        holes.append((shapely.Point(p['x'], p['y']).buffer(p['drill'] / 2), LT.short(net)))
for v in brd['vias']:
    if LT.isddr(v['net']) and (v['net'], v['x'], v['y']) not in keep:
        continue
    g = shapely.Point(v['x'], v['y']).buffer(v['d'] / 2, quad_segs=16)
    for l in cop:
        add(l, g, v['net'])
    holes.append((shapely.Point(v['x'], v['y']).buffer(v['drill'] / 2, quad_segs=16), LT.short(v['net'])))
for t in brd['tracks']:
    l = LT.LMAP.get(t['l'])
    if l is None or (LT.isddr(t['net']) and l != 'F'):
        continue
    add(l, shapely.LineString([(t['x1'], t['y1']), (t['x2'], t['y2'])]).buffer(t['w'] / 2, quad_segs=8), t['net'])

blk = {}
for l in ('F', 'B', 'I1', 'I4'):
    items = [(g.buffer(c, quad_segs=8), n) for g, n, c in cop[l]] + [(g.buffer(LT.HOLE_CLR, quad_segs=8), n) for g, n in holes]
    blk[l] = (STRtree([g for g, n in items]), items)


def free_interval(net, l, ya, yb, xmin, xmax, w):
    """widest [lo,hi] centre-line interval containing [xmin,xmax] for a box over [ya,yb] on layer l"""
    tree, items = blk[l]
    strip = shapely.box(80, ya - w / 2, 130, yb + w / 2)
    lo, hi = 80.0, 130.0
    for k in tree.query(strip, predicate='intersects'):
        g, n = items[k]
        if n == net:
            continue
        part = g.intersection(strip)
        if part.is_empty:
            continue
        a, _, b, _ = part.bounds
        if b <= xmin - w / 2 + 1e-9:
            lo = max(lo, b + w / 2)
        elif a >= xmax + w / 2 - 1e-9:
            hi = min(hi, a - w / 2)
        else:
            return None                                 # the lattice path itself would collide (should not happen)
    return lo, hi


def via_ok(net, x, y):
    P = shapely.Point(x, y)
    pad = P.buffer(LT.VIA_D / 2, quad_segs=8); hcu = P.buffer(LT.VIA_DRILL / 2 + LT.HOLE_CLR, quad_segs=8)
    for l in ('F', 'B', 'I1', 'I4'):
        for g, n, c in cop[l]:
            if n == net:
                continue
            if g.distance(P) > 1.0:
                continue
            if g.buffer(c).intersects(pad) or g.intersects(hcu):
                return False
    for g, n in holes:
        if n != net and g.distance(P) < LT.VIA_D / 2 + LT.HOLE_CLR - 1e-9:
            return False
    return True


X0, ST = sol.get('X0', LT.X0), LT.STEP
out = {}
for n, p in sol['nets'].items():
    xs = [LT.X0 + ST * i for i in p['x']]
    j1 = p['j1']
    steps = []
    for q in range(len(xs) - 1):
        ya, yb = ys[j1 + q], ys[j1 + q + 1]
        w = LT.width_at(ya, yb)
        fi = free_interval(n, p['layer'][q], ya, yb, min(xs[q], xs[q + 1]), max(xs[q], xs[q + 1]), w)
        if fi is None:
            # the box test is conservative; the exact lattice path is clear (lattice.py tables): pin this step
            steps.append([xs[q], xs[q + 1], w, 'pin'])
            continue
        steps.append([round(fi[0], 4), round(fi[1], 4), w])
    vb = {}
    for j in p['vias']:
        x0, y = xs[j - j1], ys[j]
        if j in (p['j1'], p['j2']):
            vb[j] = [x0, x0]
            continue
        lo = hi = x0
        while lo - 0.005 > x0 - 0.3 and via_ok(n, lo - 0.005, y):
            lo -= 0.005
        while hi + 0.005 < x0 + 0.3 and via_ok(n, hi + 0.005, y):
            hi += 0.005
        vb[j] = [round(lo, 4), round(hi, 4)]
    out[n] = dict(steps=steps, vias=vb)
pg.write_json(OUT_P, out)
print('bounds for', len(out), 'nets')
