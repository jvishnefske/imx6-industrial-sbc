"""Realize a topological solution as tracks and vias (vertical / 45-degree only).

1. Positions: a linear program places every net on every cut line inside its solved gap, in the solved
   left-to-right order with track pitch, with |dx| <= dy between lines (45 degrees), pairs coupled at the
   class pitch, pulled taut (minimum lateral travel).
2. Shapes: every strip becomes vertical / 45-degree segments (diagonal-first, vertical-first or centred),
   chosen per segment by an exact clearance check (shapely) against fixed copper and already placed tracks.
   Pairs that still violate get extra separation and the LP is re-solved (order never changes).
3. Board: all DDR signal tracks/vias are replaced by the realized ones.

usage: kpy_geo.sh realize.py board.kicad_pcb model.json solution.json out.kicad_pcb [--iters 6]
"""
import sys, math, argparse
from collections import defaultdict
import numpy as np
import pcbnew
from scipy.optimize import linprog
from scipy.sparse import lil_matrix
from shapely.geometry import LineString, Point, box
from shapely.ops import unary_union
from shapely.strtree import STRtree
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

ap = argparse.ArgumentParser(); ap.add_argument('board'); ap.add_argument('model'); ap.add_argument('sol'); ap.add_argument('out')
ap.add_argument('--iters', type=int, default=8); ap.add_argument('--report', default=None)
ap.add_argument('--keep', default=None, help='JSON whose keys are nets to keep as already routed on the board')
ap.add_argument('--dumpx', default=None, help='write LP positions per net/state (for re-seeding a finer model)')
ap.add_argument('--drop', type=int, default=0, help='rounds of dropping nets that still violate (clean subset)')
a = ap.parse_args()
M = pg.read_json(a.model); SOL = pg.read_json(a.sol); SOL = SOL.get('sol', SOL)
L = M['lines']; P = M['points']; G = {g['id']: g for g in M['gaps']}
B_LO, B_HI = M['params']['B_LO'], M['params']['B_HI']
CL, HC = 0.09, 0.20
VIA_D, VIA_DR = 0.35, 0.15
W_FIELD, W_GAP = 0.076, float(__import__("os").environ.get("W_GAP", "0.10"))
PAIR_PITCH = 0.10 + 0.15
WIDE = __import__('os').environ.get('WIDE', '1') == '1'
KEEPALL = __import__('os').environ.get('KEEPALL', '1') == '1'
ATT_VIA, ATT_BALL = 0.10, 0.10      # max offset of a track end from a via / ball centre (stays inside the copper)
PAIRS = [('DRAM_DQS0_P', 'DRAM_DQS0_N'), ('DRAM_DQS1_P', 'DRAM_DQS1_N'), ('DRAM_CLK1_P', 'DRAM_CLK1_N')]
LAYID = {'B': pcbnew.B_Cu, 'I1': pcbnew.In1_Cu, 'I4': pcbnew.In4_Cu}
MM, mm = pcbnew.FromMM, pcbnew.ToMM

def in_field(y): return y <= B_LO + 1e-6 or y >= B_HI - 1e-6
def wid(y0, y1): return W_FIELD if (in_field(y0) and in_field(y1)) or in_field((y0 + y1) / 2) else W_GAP

board = pcbnew.LoadBoard(pg.path(a.board))
KEEP = set(pg.read_json(a.keep)) if a.keep else set()
short = lambda n: n.split('/')[-1]
ddr = set(M['nets'])
netobj = {}
for name, ni in board.GetNetsByName().items():
    s = short(str(name))
    if s in ddr: netobj[s] = ni

# ---------------- fixed copper per layer (everything except DDR signal tracks/vias) ----------------
obst = {l: [] for l in LAYID}     # (geometry, net, kind)
holes = []                         # (Point, radius)
for fp in board.GetFootprints():
    for p in fp.Pads():
        net = short(p.GetNetname()); c = p.GetPosition(); x, y = mm(c.x), mm(c.y)
        sz = p.GetSize(); w, h = mm(sz.x), mm(sz.y)
        if p.GetShape() == pcbnew.PAD_SHAPE_CIRCLE: geo = Point(x, y).buffer(w / 2, 16)
        else:
            bb = p.GetBoundingBox(); geo = box(mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom()))
        for l, lid in LAYID.items():
            if p.IsOnLayer(lid): obst[l].append((geo, net, 'pad'))
        if p.GetDrillSize().x > 0: holes.append((Point(x, y), mm(p.GetDrillSize().x) / 2, net))
keep_trk = defaultdict(list)                 # kept DDR nets: their copper is fixed; crossings pin their LP positions
for t in board.GetTracks():
    net = short(t.GetNetname())
    if net in ddr and net not in KEEP: continue
    if net in KEEP and t.GetClass() != 'PCB_VIA':
        l = {pcbnew.B_Cu: 'B', pcbnew.In1_Cu: 'I1', pcbnew.In4_Cu: 'I4'}.get(t.GetLayer())
        if l: keep_trk[(net, l)].append((mm(t.GetStart().x), mm(t.GetStart().y), mm(t.GetEnd().x), mm(t.GetEnd().y)))
    if t.GetClass() == 'PCB_VIA':
        c = t.GetPosition(); x, y = mm(c.x), mm(c.y); d = mm(t.GetWidth(pcbnew.F_Cu))
        for l in LAYID: obst[l].append((Point(x, y).buffer(d / 2, 16), net, 'via'))
        holes.append((Point(x, y), mm(t.GetDrillValue()) / 2, net))
    else:
        l = {pcbnew.B_Cu: 'B', pcbnew.In1_Cu: 'I1', pcbnew.In4_Cu: 'I4'}.get(t.GetLayer())
        if l is None: continue
        s, e = t.GetStart(), t.GetEnd()
        ls = LineString([(mm(s.x), mm(s.y)), (mm(e.x), mm(e.y))])
        obst[l].append((ls.buffer(mm(t.GetWidth()) / 2, 8) if ls.length > 0 else Point(mm(s.x), mm(s.y)).buffer(mm(t.GetWidth()) / 2), net, 'trk'))
TREE = {l: STRtree([g for g, _, _ in obst[l]]) for l in LAYID}
HTREE = STRtree([pt.buffer(r, 16) for pt, r, _ in holes])

def fixed_hits(geom_centre, w, l, net):
    """fixed copper/holes violating clearance for a track centreline on layer l"""
    bad = []
    tb = geom_centre.buffer(w / 2 + CL - 1e-4, 8)
    for i in TREE[l].query(tb):
        g, n2, k = obst[l][i]
        if n2 == net: continue
        if tb.intersects(g): bad.append(('copper', k, n2))
    hb = geom_centre.buffer(w / 2 + HC - 1e-4, 8)
    for i in HTREE.query(hb):
        pt, r, n2 = holes[i]
        if n2 == net: continue
        if hb.intersects(pt.buffer(r, 16)): bad.append(('hole', n2))
    return bad

# merged free intervals: the CP model cuts wide free spans into <=0.6 mm cells (only to bound sideways jumps);
# geometrically a net may sit anywhere in the whole span as long as the solved order is kept
span_of = {}
byKL = defaultdict(list)
for g in M['gaps']: byKL[(g['k'], g['l'])].append(g)
for key, gl in byKL.items():
    gl.sort(key=lambda g: g['xa']); run = [gl[0]]
    def close(run):
        lo, hi = run[0]['xa'], run[-1]['xb']
        for g in run: span_of[g['id']] = (lo, hi)
    for g in gl[1:]:
        pr = run[-1]
        if abs(g['xa'] - pr['xb']) < 1e-6 and pr['rp'] is None and g['lp'] is None: run.append(g)
        else: close(run); run = [g]
    close(run)

# ---------------- states ----------------
def on_grid(y):
    for y0 in (104.8, 112.8, 119.8):
        q = (y - y0) / 0.4
        if abs(q - round(q)) < 1e-3: return True
    return False

nets = sorted(SOL)
ST = {}                  # net -> list of state dicts
for n in nets:
    path = SOL[n]['path']; out = []
    for i, p in enumerate(path):
        y = L[p['k']]
        lin = path[i - 1]['out_layer'] if i else None
        lout = p['out_layer']
        d = dict(k=p['k'], y=y, kind=p['kind'], id=p['id'], l=p.get('l'), lin=lin, lout=lout, rank=p['rank'])
        if p['kind'] == 'gap':
            g = G[p['id']]; w = W_FIELD if in_field(y) else W_GAP
            xa_, xb_ = span_of[g['id']] if WIDE else (g['xa'], g['xb'])
            lo, hi = xa_ + w / 2, xb_ - w / 2
            if hi < lo: lo = hi = (g['xa'] + g['xb']) / 2
            d.update(lo=lo, hi=hi, layers={p['l']}, item='trk')
        else:
            x = P[p['id']]['x']
            via = p['kind'] == 'site' or (p['kind'] == 'start' and lout != 'B') or (p['kind'] == 'end' and lin != 'B')
            if p['kind'] == 'pass': d.update(lo=x, hi=x, layers={p['l']}, item='trk')
            # a track may attach anywhere well inside the via copper / ball pad; spacing uses the fixed centre
            elif via: d.update(lo=x - ATT_VIA, hi=x + ATT_VIA, layers=set(LAYID), item='via', xc=x)
            else: d.update(lo=x - ATT_BALL, hi=x + ATT_BALL, layers={'B'}, item='ball', xc=x)
        out.append(d)
    # keep positions only on the regular 0.4 mm lines and at points; the dense obstacle lines in between are
    # left to the exact clearance check (their tiny dy makes a per-line 45-degree LP over-constrained)
    if n in KEEP:
        for d in out:
            if d['kind'] in ('gap', 'pass') and d['l']:
                xs = [x1 + (x2 - x1) * (d['y'] - y1) / (y2 - y1) for (x1, y1, x2, y2) in keep_trk[(n, d['l'])]
                      if abs(y2 - y1) > 1e-9 and min(y1, y2) - 1e-6 <= d['y'] <= max(y1, y2) + 1e-6]
                if xs: d['lo'] = d['hi'] = sum(xs) / len(xs)
            elif 'xc' in d: d['lo'] = d['hi'] = d['xc']
    keep = out if KEEPALL else [d for i, d in enumerate(out) if i == 0 or i == len(out) - 1 or d['kind'] != 'gap' or on_grid(d['y'])]
    ST[n] = keep

def half(st, y):
    w = W_FIELD if in_field(y) else W_GAP
    if st['item'] == 'via': return max(VIA_D / 2 + CL, VIA_DR / 2 + HC) - CL   # so that sep = half_a + half_b + CL
    if st['item'] == 'ball': return 0.175
    return w / 2

# ---------------- LP ----------------
idx = {}
for n in nets:
    for i, st in enumerate(ST[n]): idx[(n, i)] = len(idx)
NX = len(idx)
extra_sep = defaultdict(float)        # (k, netA, netB) -> extra centre separation

def solve_lp():
    rows, rhs = [], []
    nv = NX
    cost = {}
    def newvar(c):
        nonlocal nv
        cost[nv] = c; nv += 1; return nv - 1
    bounds_x = [None] * NX
    for n in nets:
        for i, st in enumerate(ST[n]): bounds_x[idx[(n, i)]] = (st['lo'], st['hi'])
    # lateral + reach
    reachvars = []
    for n in nets:
        s = ST[n]
        for i in range(len(s) - 1):
            a_, b_ = idx[(n, i)], idx[(n, i + 1)]; dy = s[i + 1]['y'] - s[i]['y']
            d = newvar(1.0); sl = newvar(1000.0); reachvars.append((sl, n, i))
            rows += [({b_: 1, a_: -1, d: -1}, 0), ({a_: 1, b_: -1, d: -1}, 0)]            # |dx| <= d
            rows += [({b_: 1, a_: -1, sl: -1}, dy), ({a_: 1, b_: -1, sl: -1}, dy)]         # |dx| <= dy + slack
    # order / pitch per line and layer
    at = defaultdict(list); sepvars = []
    for n in nets:
        for i, st in enumerate(ST[n]):
            for l in st['layers']: at[(st['k'], l)].append((st['rank'], n, i))
    for (k, l), lst in at.items():
        lst.sort()
        if not KEEPALL and not on_grid(L[k]) and not any(ST[n][i]['kind'] != 'gap' for _, n, i in lst): continue
        for (ra, na, ia), (rb, nb, ib) in zip(lst, lst[1:]):
            sa, sb = ST[na][ia], ST[nb][ib]; y = sa['y']
            sep = half(sa, y) + half(sb, y) + CL + extra_sep[(k, na, nb)]
            if sa['item'] == 'via' and sb['item'] == 'via': sep = max(sep, 0.5)
            sv = newvar(300.0); sepvars.append((sv, k, l, na, nb))
            coef = {sv: -1}; rhs_ = -sep                                              # xa - xb - short <= -sep
            if 'xc' in sa: rhs_ -= sa['xc']
            else: coef[idx[(na, ia)]] = 1
            if 'xc' in sb: rhs_ += sb['xc']
            else: coef[idx[(nb, ib)]] = -1
            if len(coef) == 1 and rhs_ >= -1e-9: continue                             # two fixed centres already apart
            rows.append((coef, rhs_))
    # pairs coupled at the class pitch inside the gap region
    for pp, nn in PAIRS:
        if pp not in ST or nn not in ST: continue
        kp = {st['k']: i for i, st in enumerate(ST[pp])}; kn = {st['k']: i for i, st in enumerate(ST[nn])}
        for k in set(kp) & set(kn):
            sp, sn = ST[pp][kp[k]], ST[nn][kn[k]]
            if not (B_LO < sp['y'] < B_HI) or sp['item'] != 'trk' or sn['item'] != 'trk' or sp['layers'] != sn['layers']: continue
            lo_, hi_ = (pp, nn) if sp['rank'] < sn['rank'] else (nn, pp)
            xa_, xb_ = idx[(lo_, (kp if lo_ == pp else kn)[k])], idx[(hi_, (kp if hi_ == pp else kn)[k])]
            e = newvar(50.0)
            rows += [({xb_: 1, xa_: -1, e: -1}, PAIR_PITCH), ({xa_: 1, xb_: -1, e: -1}, -PAIR_PITCH)]
    A = lil_matrix((len(rows), nv)); b = np.zeros(len(rows))
    for r, (coef, c) in enumerate(rows):
        for j, v in coef.items(): A[r, j] = v
        b[r] = c
    cvec = np.zeros(nv)
    for j, c in cost.items(): cvec[j] = c
    bnds = bounds_x + [(0, None)] * (nv - NX)
    res = linprog(cvec, A_ub=A.tocsr(), b_ub=b, bounds=bnds, method='highs')
    if res.status != 0: raise RuntimeError('LP failed: %s' % res.message)
    X = {key: float(res.x[j]) for key, j in idx.items()}
    slack = sum(res.x[j] for j, c in cost.items() if math.isclose(c, 1000.0))
    global REACH
    REACH = [(round(float(res.x[j]), 3), n_, i_) for (j, n_, i_) in reachvars if res.x[j] > 1e-4]
    short_ = [(round(res.x[j], 3), L[k], l, na, nb) for (j, k, l, na, nb) in sepvars if res.x[j] > 1e-4]
    if short_: print('  pitch shortfalls', len(short_), sorted(short_, reverse=True)[:8], flush=True)
    return X, slack

# ---------------- shapes ----------------
def shapes(x0, y0, x1, y1):
    dx = x1 - x0; dy = y1 - y0; ad = abs(dx)
    if ad < 1e-6: return [('V', [(x0, y0), (x1, y1)])]
    if ad > dy + 1e-6: return [('X', [(x0, y0), (x1, y1)])]            # steeper than 45: flagged
    sg = 1 if dx > 0 else -1
    out = [('DV', [(x0, y0), (x1, y0 + ad), (x1, y1)]), ('VD', [(x0, y0), (x0, y1 - ad), (x1, y1)])]
    for f in (0.5, 0.25, 0.75):                    # diagonal placed at a fraction of the free vertical run
        m0 = y0 + (dy - ad) * f
        out.append(('M%d' % int(f * 100), [(x0, y0), (x0, m0), (x1, m0 + ad), (x1, y1)]))
    return [(k, [p for i, p in enumerate(pts) if i == 0 or math.dist(p, pts[i - 1]) > 1e-6]) for k, pts in out]

def build(X):
    placed = {l: [] for l in LAYID}     # (geom, net, w)
    segs = defaultdict(list); viol = []; nonfortyfive = []
    order = sorted(((ST[n][i]['k'], ST[n][i]['rank'], n, i) for n in nets if n not in KEEP for i in range(len(ST[n]) - 1)))
    last_kind = {}
    for k, r, n, i in order:
        s0, s1 = ST[n][i], ST[n][i + 1]; l = s0['lout']
        x0, x1 = X[(n, i)], X[(n, i + 1)]
        w = wid(s0['y'], s1['y'])
        cands = shapes(x0, s0['y'], x1, s1['y'])
        pref = last_kind.get((k, l))
        cands.sort(key=lambda c: 0 if c[0] == pref else 1)
        best = None
        for kind, pts in cands:
            ls = LineString(pts)
            hits = fixed_hits(ls, w, l, n)
            tb = ls.buffer(w / 2 + CL - 1e-4, 8)
            for g, n2, w2 in placed[l]:
                if n2 != n and tb.intersects(g.buffer(w2 / 2, 8)): hits.append(('ddr', n2))
            if best is None or len(hits) < len(best[2]): best = (kind, pts, hits)
            if not hits: break
        kind, pts, hits = best
        if kind == 'X': nonfortyfive.append((n, s0['y']))
        if hits: viol.append((n, k, l, kind, hits[:3]))
        last_kind[(k, l)] = kind
        ls = LineString(pts); placed[l].append((ls, n, w))
        segs[n].append((l, w, pts))
    return segs, viol, nonfortyfive

dropped = {}
def run_iters():
    global X, slack, segs, viol, n45
    it = 0
    while True:
        X, slack = solve_lp()
        segs, viol, n45 = build(X)
        print('iter %d: nets %d LP slack %.3f, violations %d, non-45 %d' % (it, len(nets), slack, len(viol), len(n45)), flush=True)
        if not viol or it >= a.iters: return it
        if not grow(viol): return it
        it += 1

def grow(viol):
    grew = 0
    for (n, k, l, kind, hits) in viol:
        for h in hits:
            if h[0] == 'ddr':
                n2 = h[1]
                for kk in (k, k + 1):
                    for (pa, pb) in ((n, n2), (n2, n)):
                        extra_sep[(kk, pa, pb)] += 0.03; grew += 1
    return grew

def reindex():
    idx.clear()
    for n in nets:
        for i, st in enumerate(ST[n]): idx[(n, i)] = len(idx)
    global NX
    NX = len(idx)

it = run_iters()
for rnd in range(a.drop):
    if not viol and not n45: break
    bad = defaultdict(int)
    for (n, k, l, kind, hits) in viol:
        bad[n] += 1
        for h in hits:
            if h[0] == 'ddr': bad[h[1]] += 1
    for n, _ in n45: bad[n] += 2
    # drop the worst offenders (largest share first), at most a quarter of the remaining problem nets per round
    worst = [n for n in sorted(bad, key=lambda n: -bad[n]) if n not in KEEP][:max(1, len(bad) // 4)]
    if not worst: break
    for n in worst:
        dropped[n] = dict(round=rnd, issues=bad[n]); nets.remove(n); ST.pop(n)
    reindex()
    print('drop round %d: dropped %s' % (rnd, worst), flush=True)
    it = run_iters()

# ---------------- write board ----------------
# DQ pin swaps: the solved end ball of each net gets that net on U2 (schematic labels are edited separately)
u2 = board.FindFootprintByReference('U2')
u2pads = {p.GetNumber(): p for p in u2.Pads()}
swapmap = {}
for n in SOL:
    ball = P[SOL[n]['path'][-1]['id']]['own']
    pad = u2pads[ball]
    if short(pad.GetNetname()) != n: swapmap[ball] = (short(pad.GetNetname()), n)
for ball, (old, new) in swapmap.items(): u2pads[ball].SetNet(netobj[new])
if swapmap: print('U2 pin swaps:', {b: '%s->%s' % on for b, on in sorted(swapmap.items())})
for t in list(board.GetTracks()):
    if short(t.GetNetname()) in ddr and short(t.GetNetname()) not in KEEP: board.Remove(t)
nt = nv_ = 0
def add_track(n, l, w, p0, p1):
    global nt
    if math.dist(p0, p1) < 1e-4: return
    t = pcbnew.PCB_TRACK(board); t.SetLayer(LAYID[l]); t.SetWidth(MM(w)); t.SetNet(netobj[n])
    t.SetStart(pcbnew.VECTOR2I(MM(p0[0]), MM(p0[1]))); t.SetEnd(pcbnew.VECTOR2I(MM(p1[0]), MM(p1[1]))); board.Add(t); nt += 1
def add_via(n, x, y):
    global nv_
    v = pcbnew.PCB_VIA(board); v.SetViaType(pcbnew.VIATYPE_THROUGH); v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    v.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y))); v.SetWidth(MM(VIA_D)); v.SetDrill(MM(VIA_DR)); v.SetNet(netobj[n]); board.Add(v); nv_ += 1
for n in nets:
    if n in KEEP: continue
    for (l, w, pts) in segs[n]:
        for p0, p1 in zip(pts, pts[1:]): add_track(n, l, w, p0, p1)
    for i, st in enumerate(ST[n]):
        if st['item'] == 'via': add_via(n, st['xc'], st['y'])
board.Save(pg.path(a.out))
if a.dumpx:
    pg.write_json(a.dumpx, {n: [{'k': st['k'], 'kind': st['kind'], 'id': st['id'], 'l': st['l'], 'lout': st['lout'],
                                 'x': X[(n, i)]} for i, st in enumerate(ST[n])]
                            for n in nets})
rep = dict(swaps={b: list(on) for b, on in swapmap.items()}, dropped=dropped, reach=[(v, n, ST[n][i]['kind'], ST[n][i + 1]['kind'], ST[n][i]['y'], ST[n][i]['lout']) for v, n, i in sorted(REACH, reverse=True)],
           nets=len(nets), tracks=nt, vias=nv_, violations=viol, non45=n45, lp_slack=slack, iters=it)
if a.report: pg.write_json(a.report, rep, indent=1, default=str)
print('nets', len(nets), 'tracks', nt, 'vias', nv_, 'violations', len(viol), 'non-45', len(n45))
for v in viol[:20]: print('  ', v)
