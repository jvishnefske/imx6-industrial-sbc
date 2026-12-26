"""Topological model builder for the U1<->U2 DDR3 interface (no solver, no pcbnew).

Routes are vertical/45-degree only and strictly monotone in +y (U1 -> U2), so every route
crosses every horizontal cut line exactly once.  The topology of a solution is therefore:
  - for every cut line: which free interval ("gap") of which layer each net crosses, or which
    point (terminal ball / via site) it sits on, and the left-to-right order of nets in a gap;
  - order of two nets on the same layer is preserved between consecutive cut lines.
This file computes the cut lines, the gaps with capacities, candidate via sites, and the fixed
"walls" (obstacles present on two consecutive lines) that a net may not cross.

usage: python3 build_model.py geo.json nets.json model.json [extra_sites.json]
  geo.json  : tools/sat/extract.py output for the snapshot board
  nets.json : tools/sat/data/nets.json (U1/U2 terminal balls per DDR net)
"""
import math, sys
from collections import defaultdict
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

GEO, NETS, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
G = pg.read_json(GEO); N = pg.read_json(NETS)
EXTRA = pg.read_json(sys.argv[4]) if len(sys.argv) > 4 and sys.argv[4] != '-' else []
MOVE = '--move' in sys.argv     # allow via sites blocked only by movable top-side passives (cost: move the part)

LAYERS = ['B', 'I1', 'I4']
XMIN, XMAX = 93.5, 112.5
CL, HC = 0.09, 0.20                     # copper clearance (DRAM net class), hole-to-copper clearance
SITE_D, SITE_DR = 0.35, 0.15            # new via = filled/capped VIP size
R_SITE = max(SITE_D / 2 + CL, SITE_DR / 2 + HC)          # 0.275 keep-out of a used via site
W_GAPTRK = float(__import__('os').environ.get('W_GAPTRK', '0.09'))   # track width between the chips (>=0.1 for the build)
CELL = float(__import__('os').environ.get('CELL', '0.6'))    # max width of one gap cell
REACH_PT = float(__import__('os').environ.get('REACH_PT', '0.19'))   # 45-deg reach slack at a ball/via (track may end off-centre)
REACH_GAP = float(__import__('os').environ.get('REACH_GAP', '0.08')) # 45-deg reach slack between two gap cells
B_LO, B_HI = 112.2, 120.2               # B.Cu allowed only for y <= B_LO (U1 side) or y >= B_HI (U2 side)
U1_FIELD_END, U2_FIELD_START = 112.2, 120.2

def track_ws(y):
    """(width, space) used for capacity on a cut line: 3-mil fan-out tracks inside the BGA areas."""
    return (0.076, 0.09) if (y <= U1_FIELD_END or y >= U2_FIELD_START) else (W_GAPTRK, 0.09)

def cap(width, y):
    w, s = track_ws(y)
    return max(0, int(math.floor((width + s) / (w + s) + 1e-9)))

ddr = set(N)
# ---------------- fixed obstacles (everything except DDR signal tracks/vias) ----------------
discs = []    # (id, layers, x, y, R)   R = keep-out radius for a track EDGE
segs = []     # (id, layer, x1, y1, x2, y2, R)
oid = 0
for p in G['pads']:
    if p['ref'] in ('U1', 'U2') and 'B' in p['lay']:
        discs.append((oid, ['B'], p['x'], p['y'], max(p['w'], p['h']) / 2 + CL)); oid += 1
for v in G['vias']:
    if v['net'] in ddr: continue
    R = max(v['d'] / 2 + CL, v['drill'] / 2 + HC)
    discs.append((oid, LAYERS, v['x'], v['y'], R)); oid += 1
for t in G['tracks']:
    if t['net'] in ddr or t['l'] not in LAYERS: continue
    segs.append((oid, t['l'], t['x1'], t['y1'], t['x2'], t['y2'], t['w'] / 2 + CL)); oid += 1

# F.Cu copper (for via-site legality only; we never route on F.Cu)
fpads = [p for p in G['pads'] if 'F' in p['lay']]
ftrk = [t for t in G['tracks'] if t['l'] == 'F']

def pt_seg(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1; L2 = dx * dx + dy * dy
    t = 0 if L2 == 0 else max(0, min(1, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))

def pt_rect(px, py, p):
    dx = max(abs(px - p['x']) - p['w'] / 2, 0); dy = max(abs(py - p['y']) - p['h'] / 2, 0)
    return math.hypot(dx, dy)

import re as _re
MOVABLE = _re.compile(r'^(C|R)\d+$')         # small top-side passives that may be relocated to free a via site
# F.Cu tracks belong to the part whose pad one of their ends touches (they move with the part)
def _in_pad(x, y, p): return abs(x - p['x']) <= p['w'] / 2 + 1e-3 and abs(y - p['y']) <= p['h'] / 2 + 1e-3
ftrk_ref = []
for t in ftrk:
    refs = {p['ref'] for p in fpads if p['net'] == t['net'] and (_in_pad(t['x1'], t['y1'], p) or _in_pad(t['x2'], t['y2'], p))}
    ftrk_ref.append(sorted(refs))

def site_check(x, y, own_ball=None, net=None):
    """legal position for a new 0.35/0.15 through via.
    returns (ok, movers): ok=True with movers=[] if free; ok=True with movers=[refs] if only movable top-side
    passives (and their own F.Cu stubs) block it; ok=False if fixed copper blocks it."""
    r = SITE_D / 2
    if not (XMIN + 0.5 < x < XMAX - 0.5): return False, None
    for (i, lays, cx, cy, R) in discs:
        if own_ball is not None and abs(cx - own_ball[0]) < 1e-3 and abs(cy - own_ball[1]) < 1e-3: continue
        d = math.hypot(x - cx, y - cy)
        is_ball = (lays == ['B'])
        need = (r + (R - CL) + CL) if is_ball else max(r + (R - CL), 0.5)   # pad-pad clearance / via spacing
        if d < need - 1e-6: return False, None
    for (i, l, x1, y1, x2, y2, R) in segs:
        if pt_seg(x, y, x1, y1, x2, y2) < r + R - 1e-6: return False, None
    movers = set()
    for p in fpads:
        if net is not None and p['net'] == net: continue          # own-net copper may touch the via
        if pt_rect(x, y, p) < r + CL - 1e-6:
            if MOVABLE.match(p['ref']): movers.add(p['ref'])
            else: return False, None
    for t, refs in zip(ftrk, ftrk_ref):
        if net is not None and t['net'] == net: continue
        if pt_seg(x, y, t['x1'], t['y1'], t['x2'], t['y2']) < r + t['w'] / 2 + CL - 1e-6:
            if refs and all(MOVABLE.match(q) for q in refs): movers |= set(refs)
            else: return False, None
    return True, sorted(movers)

def site_ok(x, y, own_ball=None, net=None):
    ok, mv = site_check(x, y, own_ball, net)
    return ok and not mv

# ---------------- terminals and candidate end balls (DQ swaps) ----------------
LANE = {0: ['DRAM_D%d' % i for i in range(8)], 1: ['DRAM_D%d' % i for i in range(8, 16)]}
lane_of = {}
for ln, nets in LANE.items():
    for n in nets: lane_of[n] = ln
for ln, extra in ((0, ['DRAM_DQM0', 'DRAM_DQS0_P', 'DRAM_DQS0_N']), (1, ['DRAM_DQM1', 'DRAM_DQS1_P', 'DRAM_DQS1_N'])):
    for n in extra: lane_of[n] = ln
# byte sets on U2 as currently mapped (lane -> byte); swaps: bits 1..7 permute inside the byte; whole lanes may swap bytes
bytes_ = {}
for ln in (0, 1):
    b0 = LANE[ln][0]
    bytes_[ln] = dict(bit0=N[b0]['U2'][0], bits=[N[n]['U2'][0] for n in LANE[ln][1:]],
                      dqm=N['DRAM_DQM%d' % ln]['U2'][0], dqsp=N['DRAM_DQS%d_P' % ln]['U2'][0],
                      dqsn=N['DRAM_DQS%d_N' % ln]['U2'][0])
u2pos = {}
for p in G['pads']:
    if p['ref'] == 'U2': u2pos[p['num']] = (p['x'], p['y'])

def role(n):
    if n in lane_of:
        ln = lane_of[n]
        if n == LANE[ln][0]: return (ln, 'bit0')
        if 'DQM' in n: return (ln, 'dqm')
        if n.endswith('_P') and 'DQS' in n: return (ln, 'dqsp')
        if n.endswith('_N') and 'DQS' in n: return (ln, 'dqsn')
        return (ln, 'bits')
    return None

def end_candidates(n, swap):
    r = role(n)
    if r is None: return [N[n]['U2'][0]]
    ln, kind = r
    byte = bytes_[1 - ln] if swap else bytes_[ln]
    return list(byte[kind]) if kind == 'bits' else [byte[kind]]

# ---------------- points: terminals + via sites ----------------
points = []   # dict(id, x, y, kind, nets(list or None=any), layers, vipable)
def add_point(x, y, kind, nets, layers, vipable=False, own=None):
    points.append(dict(id=len(points), x=round(x, 4), y=round(y, 4), kind=kind, nets=nets, layers=layers,
                       vipable=vipable, own=own)); return points[-1]['id']

start_pt, end_pts = {}, defaultdict(dict)     # end_pts[net][ball] = point id (both swap states)
ball_pt = {}
for n, info in N.items():
    b, x, y, _ = info['U1']
    ok, mv = site_check(x, y, own_ball=(x, y), net=n) if MOVE else (site_ok(x, y, own_ball=(x, y), net=n), [])
    start_pt[n] = add_point(x, y, 'u1ball', [n], ['B'] + (['I1', 'I4'] if ok else []), vipable=ok, own=b)
    points[start_pt[n]]['move'] = mv or []
all_end_balls = set()
for n in N:
    for sw in (False, True):
        for b in end_candidates(n, sw): all_end_balls.add(b)
u2net = {p['num']: p['net'] for p in G['pads'] if p['ref'] == 'U2'}
for b in sorted(all_end_balls):
    x, y = u2pos[b]
    ok, mv = site_check(x, y, own_ball=(x, y), net=u2net.get(b)) if MOVE else (site_ok(x, y, own_ball=(x, y), net=u2net.get(b)), [])
    ball_pt[b] = add_point(x, y, 'u2ball', [], ['B'] + (['I1', 'I4'] if ok else []), vipable=ok, own=b)
    points[ball_pt[b]]['move'] = mv or []
for n in N:
    for sw in (False, True):
        for b in end_candidates(n, sw):
            end_pts[n][b] = ball_pt[b]
            if n not in points[ball_pt[b]]['nets']: points[ball_pt[b]]['nets'].append(n)

def grid(a, b, step):
    k = 0; out = []
    while a + k * step <= b + 1e-9: out.append(round(a + k * step, 4)); k += 1
    return out

cand = set()
# U1 area: interstitial (x = 100.4 + 0.8i, y = 105.2 + 0.8j) and via rows below the field on a 0.4 grid
for x in grid(94.0, 112.0, 0.8):
    for y in grid(105.2, 110.0, 0.8): cand.add((round(x + 0.4, 4), y))
for x in grid(94.0, 112.0, 0.4):
    for y in grid(110.4, 112.4, 0.4): cand.add((x, y))
# mid gap (sparse, used only when the via budget allows a mid-route layer change)
for x in grid(94.4, 112.0, 0.8):
    for y in grid(112.8, 119.6, 0.8): cand.add((x, y))
# U2 area: x on the U2 interstitial columns (U2 col +-0.4), y on the U2 0.4 grid
u2cols = sorted({round(p['x'], 2) for p in G['pads'] if p['ref'] == 'U2'})
for c in u2cols:
    for x in (c - 0.4, c + 0.4):
        for y in grid(120.2, 129.8, 0.4): cand.add((round(x, 4), y))
for e in EXTRA: cand.add((round(e[0], 4), round(e[1], 4)))
nsite = 0
for (x, y) in sorted(cand):
    if any(abs(x - p['x']) < 1e-3 and abs(y - p['y']) < 1e-3 for p in points): continue
    ok, mv = site_check(x, y) if MOVE else (site_ok(x, y), [])
    if ok:
        pid = add_point(x, y, 'site', None, list(LAYERS)); points[pid]['move'] = mv or []; nsite += 1

# ---------------- cut lines ----------------
ys = set()
for y in grid(104.8, 112.4, 0.4): ys.add(y)
for y in grid(112.8, 119.6, 0.4): ys.add(y)
for y in grid(119.8, 129.8, 0.4): ys.add(y)
for p in points: ys.add(round(p['y'], 4))
for (i, lays, x, y, R) in discs:
    if 104.0 <= y <= 130.0: ys.add(round(y, 4))
for (i, l, x1, y1, x2, y2, R) in segs:
    for y in (y1, y2):
        if 104.0 <= y <= 130.0: ys.add(round(y, 4))
ymin = min(points[start_pt[n]]['y'] for n in N); ymax = max(points[ball_pt[b]]['y'] for b in ball_pt)
ys = sorted(y for y in ys if ymin - 1e-6 <= y <= ymax + 1e-6)
lines = []
for y in ys:
    if lines and y - lines[-1] < 0.03: continue
    lines.append(y)
line_of = lambda y: min(range(len(lines)), key=lambda k: abs(lines[k] - y))
for p in points: p['line'] = line_of(p['y'])

def b_allowed(y): return y <= B_LO + 1e-6 or y >= B_HI - 1e-6

# ---------------- per line / layer: blocked spans, gaps, walls ----------------
def seg_span(y, x1, y1, x2, y2, R):
    """x-extent of {points within R of segment} on horizontal line y (None if empty)"""
    lo, hi = None, None
    for i in range(201):
        t = i / 200; px = x1 + t * (x2 - x1); py = y1 + t * (y2 - y1)
        dy = abs(py - y)
        if dy < R:
            h = math.sqrt(R * R - dy * dy)
            lo = px - h if lo is None else min(lo, px - h); hi = px + h if hi is None else max(hi, px + h)
    return None if lo is None else (lo, hi)

gaps = []          # dict(id, k, l, xa, xb, cap00, lp, rp, capL, capR, capLR)
objs_on = {}       # (k,l) -> list of (objid, xcentre)
for k, y in enumerate(lines):
    for l in LAYERS:
        if l == 'B' and not b_allowed(y): continue
        spans = []; objs = []
        for (i, lays, cx, cy, R) in discs:
            if l not in lays: continue
            dy = abs(cy - y)
            if dy < R:
                h = math.sqrt(R * R - dy * dy); spans.append((cx - h, cx + h)); objs.append((i, cx))
        for (i, sl, x1, y1, x2, y2, R) in segs:
            if sl != l: continue
            sp = seg_span(y, x1, y1, x2, y2, R)
            if sp: spans.append(sp); objs.append((i, (sp[0] + sp[1]) / 2))
        objs_on[(k, l)] = objs
        spans.sort(); merged = []
        for a, b in spans:
            if merged and a <= merged[-1][1]: merged[-1][1] = max(merged[-1][1], b)
            else: merged.append([a, b])
        free = []; cur = XMIN
        for a, b in merged:
            if a > cur: free.append((cur, a))
            cur = max(cur, b)
        if cur < XMAX: free.append((cur, XMAX))
        pts = sorted((p for p in points if p['line'] == k and l in p['layers']), key=lambda p: p['x'])
        for (a, b) in free:
            inside = [p for p in pts if a < p['x'] < b]
            bounds = [(a, None)] + [(p['x'], p['id']) for p in inside] + [(b, None)]
            w, s_ = track_ws(y)
            # a boundary point may hold nothing ('0'), a pass-through track ('t') or a via ('v')
            shrink = {'0': 0.0, 't': w / 2 + s_, 'v': R_SITE}
            for (XA, LP), (XB, RP) in zip(bounds[:-1], bounds[1:]):
                # wide free spans are cut into cells <= CELL wide so a net's position is known to ~CELL/2
                # (otherwise a net could jump sideways through one wide gap and break the 45-degree rule)
                ncell = max(1, int(math.ceil((XB - XA) / CELL - 1e-9)))
                edges = [XA + (XB - XA) * i / ncell for i in range(ncell + 1)]
                for ci in range(ncell):
                    xa, xb = edges[ci], edges[ci + 1]
                    lp = LP if ci == 0 else None
                    rp = RP if ci == ncell - 1 else None
                    caps = {}
                    for a in ('0', 't', 'v'):
                        if lp is None and a != '0': continue
                        for b in ('0', 't', 'v'):
                            if rp is None and b != '0': continue
                            caps[a + b] = cap((xb - shrink[b]) - (xa + shrink[a]), y)
                    c00 = caps['00']
                    if c00 <= 0: continue
                    gaps.append(dict(id=len(gaps), k=k, l=l, xa=round(xa, 4), xb=round(xb, 4), cap00=c00,
                                     lp=lp, rp=rp, caps=caps, cell=(ncell > 1)))
        # points inside blocked spans are unusable on this layer (e.g. site under a track) -> drop layer
        for p in pts:
            if any(a - 1e-6 <= p['x'] <= b + 1e-6 for a, b in merged) and p['kind'] == 'site':
                p.setdefault('bad', []).append((k, l))
# walls: object present on lines k and k+1 (same layer)
walls = []
for k in range(len(lines) - 1):
    for l in LAYERS:
        A = dict(objs_on.get((k, l), [])); B = dict(objs_on.get((k + 1, l), []))
        for i in set(A) & set(B):
            walls.append((k, l, round(A[i], 4), round(B[i], 4)))
points = [p for p in points if not p.get('bad')] if False else points
bad_sites = sum(1 for p in points if p.get('bad'))
for p in points:
    if p.get('bad'): p['layers'] = []     # site collides with fixed copper on some layer -> unusable

model = dict(lines=lines, layers=LAYERS, gaps=gaps, points=points, walls=walls, start=start_pt,
             end={n: end_pts[n] for n in N}, lane_of=lane_of, lanes=LANE, bytes=bytes_,
             roles={n: role(n) for n in N}, nets=list(N), R_SITE=R_SITE,
             cand_end={n: {'noswap': end_candidates(n, False), 'swap': end_candidates(n, True)} for n in N},
             params=dict(reach_pt=REACH_PT, reach_gap=REACH_GAP, cell=CELL, CL=CL, HC=HC, B_LO=B_LO, B_HI=B_HI, track=dict(field=(0.076, 0.09), gap=(W_GAPTRK, 0.09))))
pg.write_json(OUT, model)
print('move sites', sum(1 for p in points if p.get('move') and p['layers'] and p['kind']=='site'), 'move VIP balls', sum(1 for p in points if p.get('move') and p['kind']!='site' and p['vipable']),
      'movers', sorted({r for p in points for r in (p.get('move') or []) if p['layers']}))
print('lines', len(lines), 'gaps', len(gaps), 'points', len(points), 'sites', nsite, 'bad sites', bad_sites,
      'walls', len(walls), 'vipable U1', sum(points[start_pt[n]]['vipable'] for n in N),
      'vipable U2 balls', sum(points[ball_pt[b]]['vipable'] for b in ball_pt))
