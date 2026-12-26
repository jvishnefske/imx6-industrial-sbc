"""Bus regularisation of the gap section (run with kpy_geo.sh).

Takes an explicit-geometry solution (geomopt.py output: per net segs [layer, p0, p1] + vias), groups nets that
cross the gap on the same layer next to each other with similar lateral shift, and replaces each group's gap
section (GAP_Y0..GAP_Y1) with a busroute bus: comb fan-in at the gap top, lanes at constant pitch on a
fewest-bend spine with concentric mitred 45 deg corners, comb fan-out at the gap bottom.  A replacement is kept
only if it is exactly clean (shapely, 0.09 clearance) against fixed copper and every other net's current geometry.

usage: kpy_geo.sh regularize.py board_prebus.kicad_pcb lp.json out.json [--pitch 0.2] [--report r.json]
"""
import sys, json, math, argparse
import shapely
from shapely import STRtree
sys.path.insert(0, __import__('os').path.dirname(__file__))
sys.path.insert(0, __import__('os').path.join(__import__('os').path.dirname(__file__), '..'))
import pathguard as pg
import features as F
import busroute as BR

ap = argparse.ArgumentParser()
ap.add_argument('board'); ap.add_argument('sol'); ap.add_argument('out')
ap.add_argument('--pitch', type=float, default=0.2)
ap.add_argument('--g0', type=float, default=111.2); ap.add_argument('--g1', type=float, default=121.2)
ap.add_argument('--maxgap', type=float, default=0.45, help='max x gap between neighbours to join a bus (mm)')
ap.add_argument('--maxdshift', type=float, default=0.8, help='max difference of lateral shift inside a bus (mm)')
ap.add_argument('--report')
a = ap.parse_args()
S = pg.read_json(a.sol)
G0, G1 = a.g0, a.g1
isddr = lambda n: 'DRAM_' in n and 'VREF' not in n and 'ZQ' not in n
LMAP = {'I1': 'I1', 'I4': 'I4', 'B': 'B'}

fixed = [(g, n, l) for g, n, l in BR.load_obstacles(a.board) if not isddr(n)]
fixed_by_l = {}
for g, n, l in fixed:
    fixed_by_l.setdefault(l, []).append((g, n))


def x_at(segs, y):
    for l, p0, p1 in segs:
        if min(p0[1], p1[1]) - 1e-9 <= y <= max(p0[1], p1[1]) + 1e-9 and abs(p1[1] - p0[1]) > 1e-9:
            t = (y - p0[1]) / (p1[1] - p0[1])
            return l, p0[0] + t * (p1[0] - p0[0])
    return None, None


def gap_layer(segs):
    ls = {l for l, p0, p1 in segs if min(p0[1], p1[1]) >= G0 - 1e-6 and max(p0[1], p1[1]) <= G1 + 1e-6}
    return ls.pop() if len(ls) == 1 else None


nets = S['nets']
for n, p in nets.items():                       # split every segment at the gap boundaries
    out = []
    for l, p0, p1 in p['segs']:
        cuts = sorted({p0[1], p1[1]} | {y for y in (G0, G1) if min(p0[1], p1[1]) < y < max(p0[1], p1[1])})
        if p1[1] < p0[1]:
            cuts = cuts[::-1]
        for ya, yb in zip(cuts, cuts[1:]):
            fa = (ya - p0[1]) / (p1[1] - p0[1]) if p1[1] != p0[1] else 0
            fb = (yb - p0[1]) / (p1[1] - p0[1]) if p1[1] != p0[1] else 1
            out.append([l, [p0[0] + fa * (p1[0] - p0[0]), ya], [p0[0] + fb * (p1[0] - p0[0]), yb]])
        if len(cuts) < 2:
            out.append([l, p0, p1])
    p['segs'] = out
info = {}
for n, p in nets.items():
    segs = [(l, tuple(p0), tuple(p1)) for l, p0, p1 in p['segs']]
    gl = gap_layer(segs)
    if gl is None:
        continue
    _, xt = x_at(segs, G0); _, xb = x_at(segs, G1)
    if xt is None or xb is None:
        continue
    info[n] = dict(layer=gl, xt=xt, xb=xb, segs=segs)

PAIRS = [('DRAM_DQS0_P', 'DRAM_DQS0_N'), ('DRAM_DQS1_P', 'DRAM_DQS1_N'), ('DRAM_CLK1_P', 'DRAM_CLK1_N')]
groups = []
for l in ('I1', 'I4'):
    lst = sorted([n for n in info if info[n]['layer'] == l], key=lambda n: info[n]['xt'])
    cur = []
    for n in lst:
        if cur:
            m = cur[-1]
            close = info[n]['xt'] - info[m]['xt'] <= a.maxgap and info[n]['xb'] - info[m]['xb'] <= a.maxgap
            sh = lambda k: info[k]['xb'] - info[k]['xt']
            if close and abs(sh(n) - sh(cur[0])) <= a.maxdshift:
                cur.append(n); continue
            groups.append((l, cur)); cur = []
        cur.append(n)
    if cur:
        groups.append((l, cur))


def other_geoms(exclude, layer):
    gs = [g for g, n in fixed_by_l.get(layer, [])]
    for n, p in nets.items():
        if n in exclude:
            continue
        for l, p0, p1 in p['segs']:
            if l == layer:
                w = 0.1 if (G0 - 1e-6 <= min(p0[1], p1[1]) and max(p0[1], p1[1]) <= G1 + 1e-6) else 0.076
                gs.append(shapely.LineString([tuple(p0), tuple(p1)]).buffer(w / 2))
        for v in p['vias']:
            gs.append(shapely.Point(*v).buffer(max(0.175, 0.075 + 0.11)))   # 0.35/0.15 via: hole clearance governs
    return gs


rep = []
for l, grp in groups:
    if len(grp) < 2:
        continue
    pairs = [list(pq) for pq in PAIRS if pq[0] in grp and pq[1] in grp]
    spec = dict(name='+'.join(n.replace('DRAM_', '') for n in grp), layer=l, nets=grp, pitch=a.pitch, width=0.1,
                fan_width=0.1, start=[[info[n]['xt'], G0] for n in grp], end=[[info[n]['xb'], G1] for n in grp],
                pairs=pairs, pair_pitch=0.25)
    obs = [(g, '_', l) for g in other_geoms(set(grp), l)]
    try:
        f = BR.build_bus(spec, obs)
    except Exception as e:
        rep.append(dict(bus=spec['name'], layer=l, kept=False, why=str(e)[:80])); continue
    bad = F.check([f], obs)
    # tracks must stay inside the gap band (the escapes outside are untouched)
    ys = [y for t in f.tracks for y in (t.y1, t.y2)]
    if bad or min(ys) < G0 - 1e-6 or max(ys) > G1 + 1e-6:
        rep.append(dict(bus=spec['name'], layer=l, kept=False, why=f'{len(bad)} clearance' if bad else 'outside gap'))
        continue
    for n in grp:
        keep = [s for s in nets[n]['segs'] if not (min(s[1][1], s[2][1]) >= G0 - 1e-6 and max(s[1][1], s[2][1]) <= G1 + 1e-6)]
        new = [[l, [t.x1, t.y1], [t.x2, t.y2]] for t in f.tracks if t.net == n]
        nets[n]['segs'] = keep + new
    rep.append(dict(bus=spec['name'], layer=l, kept=True, lanes=len(grp), pitch=a.pitch, bends=len(f.spine) - 2))
pg.write_json(a.out, S)
for r in rep:
    print(r)
if a.report:
    pg.write_json(a.report, rep, indent=1)
