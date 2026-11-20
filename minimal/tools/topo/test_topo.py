"""Synthetic unit tests for solve_topo (continuity, planarity, capacity, via budget)."""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from solve_topo import build_and_solve

def mk(layers, sites=(), gap_cap=2, nets=(('A', 1.0, 3.0), ('B', 3.0, 1.0)), nlines=6, walls=()):
    lines = [float(i) for i in range(nlines)]
    pts, start, end, cand = [], {}, {}, {}
    def addp(x, y, kind, ns, lays, own=None):
        pts.append(dict(id=len(pts), x=x, y=y, kind=kind, nets=list(ns), layers=list(lays), vipable=False,
                        own=own, line=int(y))); return pts[-1]['id']
    for (n, x0, x1) in nets:
        start[n] = addp(x0, 0.0, 'u1ball', [n], ['B'])
        b = 'E' + n; end[n] = {b: addp(x1, float(nlines - 1), 'u2ball', [n], ['B'], own=b)}
        cand[n] = dict(noswap=[b], swap=[b])
    for (x, y) in sites: addp(x, y, 'site', [], layers)
    gaps = []
    for k in range(1, nlines - 1):
        for l in layers:
            bps = sorted([p for p in pts if p['kind'] == 'site' and p['line'] == k], key=lambda p: p['x'])
            bounds = [(0.0, None)] + [(p['x'], p['id']) for p in bps] + [(4.0, None)]
            for (xa, lp), (xb, rp) in zip(bounds[:-1], bounds[1:]):
                caps = {a + b: gap_cap for a in ('0tv' if lp is not None else '0') for b in ('0tv' if rp is not None else '0')}
                gaps.append(dict(id=len(gaps), k=k, l=l, xa=xa, xb=xb, cap00=gap_cap, lp=lp, rp=rp, caps=caps))
    return dict(lines=lines, nets=[n for n, _, _ in nets], points=pts, gaps=gaps, walls=list(walls), start=start,
                end=end, cand_end=cand, roles={n: None for n, _, _ in nets}, lanes={}, lane_of={}, layers=list(layers),
                params=dict(B_LO=99, B_HI=99, track=dict(field=(0.1, 0.1), gap=(0.1, 0.1))))

def run(M, **kw):
    r = build_and_solve(M, tlimit=30, workers=8, quiet=True, phases=('route', 'vias'), **kw)
    return r.get('routed', 0), {n: s['vias'] for n, s in r.get('sol', {}).items()}

ok = True
def check(name, got, want):
    global ok
    good = got == want; ok &= good
    print(('PASS ' if good else 'FAIL ') + name, got, 'want', want)

# 1) two nets that must swap order, one layer -> only one can route
check('crossing, 1 layer', run(mk(['B']))[0], 1)
# 2) same, second layer + via sites on lines 2 and 3 -> both route, one net uses 2 vias
r = run(mk(['B', 'I1'], sites=[(2.0, 2.0), (2.0, 3.0), (0.5, 2.0), (3.5, 3.0)]))
check('crossing, 2 layers + sites', r[0], 2)
check('via count of the crossing net', sorted(r[1].values()), [0, 2])
# 3) via budget 1 -> the swap needs 2 vias (down and back up to the B-only end ball) -> 1 routed
check('crossing, 2 layers, vias<=1', run(mk(['B', 'I1'], sites=[(2.0, 2.0), (2.0, 3.0)]), vias=1)[0], 1)
# 4) capacity: three parallel nets through a 2-track gap on one layer -> 2 routed
M = mk(['B'], gap_cap=2, nets=(('A', 1.0, 1.0), ('B', 2.0, 2.0), ('C', 3.0, 3.0)))
check('capacity 2, three parallel nets', run(M)[0], 2)
# 5) planarity without crossing: parallel nets on one layer all route
M = mk(['B'], gap_cap=3, nets=(('A', 1.0, 1.0), ('B', 2.0, 2.0), ('C', 3.0, 3.0)))
check('capacity 3, three parallel nets', run(M)[0], 3)
# 6) wall: fixed obstacle on lines 2-3 between x=1 and x=3 sides; net A must go from x=1 to x=3 -> blocked
M = mk(['B'], nets=(('A', 0.6, 3.4),), walls=[(1, 'B', 2.0, 2.0), (2, 'B', 2.0, 2.0), (3, 'B', 2.0, 2.0)])
G2 = []
for g in M['gaps']:
    for (xa, xb) in ((0.0, 1.9), (2.1, 4.0)):
        G2.append(dict(g, id=len(G2), xa=xa, xb=xb))
M['gaps'] = G2
check('wall blocks crossing', run(M)[0], 0)
M['walls'] = []
check('same board without the wall routes', run(M)[0], 1)
print('ALL PASS' if ok else 'SOME FAILED')
sys.exit(0 if ok else 1)
