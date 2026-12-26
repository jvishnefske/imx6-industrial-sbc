"""v7 variant V: like solve5 but the gap is split at YM; a target net may change layer (I1<->I4) at a via
(XM, YM) -> 3 vias. Upper half ordered on (XA, XM), lower half on (XM, XB). --keep pins nets routed (lexicographic).
CP-SAT: maximum routable DDR nets under <=2 vias, monotone, planar-per-layer gap, local geometric conflicts.
usage: py_sat.sh solve.py [--lanes strict|relaxed] [--time 120] [--out sol.json]
"""
import sys, itertools, collections, argparse, time
from ortools.sat.python import cp_model
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

ap = argparse.ArgumentParser()
ap.add_argument('--lanes', default='strict')       # strict: whole lane on one layer; relaxed: any layer
ap.add_argument('--time', type=float, default=120)
ap.add_argument('--out', default='sol.json')
ap.add_argument('--pitch', type=float, default=0.18)
ap.add_argument('--greedy', action='store_true')
ap.add_argument('--opts', default='opts.json')
ap.add_argument('--cv', type=float, default=0.35)   # gap-via centre to track centre
ap.add_argument('--keep', default=None)
ap.add_argument('--targets', default='')
ap.add_argument('--ym', type=float, default=115.8)
ap.add_argument('--cvs', type=float, default=0.32)   # swap via (0.35/0.15) centre to other-net track centre
A = ap.parse_args()

D = pg.read_json(A.opts); OPTS = D['opts']; CONF = D['conf']; YA, YB = D['YA'], D['YB']
_NI = pg.read_json('nets.json')
def _xr(o):
    xs = [v for s in o['segs'] for v in (s[1], s[3])] + [v[0] for v in o['vias']]
    return min(xs), max(xs)
_drop = set()
for k, o in enumerate(OPTS):
    x1, x2 = _NI[o['net']]['U1'][1], _NI[o['net']]['U2'][1]
    lo, hi = _xr(o)
    if lo < min(x1, x2) - 2.0 - 1e-6 or hi > max(x1, x2) + 2.0 + 1e-6: _drop.add(k)
print('options dropped for lateral excursion >2 mm:', len(_drop), 'of', len(OPTS))
NETS = list(pg.read_json('nets.json'))
GAPV = [(104.6, 112.3), (98.9, 113.3), (107.0, 116.4), (100.4, 118.5), (107.4, 119.0)]
CV = A.cv          # track centre to gap-via centre (B: 0.1 hole r + 0.2 hole clr + 0.045 hw; A: 0.05+0.15+0.038)
S = 100            # 0.01 mm units
P = round(A.pitch * S)
H = YB - YA
short = lambda n: n.replace('DRAM_', '')
LANE0 = ['D0', 'D1', 'D2', 'D3', 'D4', 'D5', 'D6', 'D7', 'DQM0', 'DQS0_P', 'DQS0_N']
LANE1 = ['D8', 'D9', 'D10', 'D11', 'D12', 'D13', 'D14', 'D15', 'DQM1', 'DQS1_P', 'DQS1_N']
PAIRS = [('DQS0_P', 'DQS0_N'), ('DQS1_P', 'DQS1_N'), ('CLK1_P', 'CLK1_N')]
nid = {short(n): i for i, n in enumerate(NETS)}

by = collections.defaultdict(list)
for k, o in enumerate(OPTS):
    if k not in _drop: by[(o['net'], o['side'])].append(k)
confs = collections.defaultdict(set)
for a, b in CONF: confs[a].add(b); confs[b].add(a)

def reach_ok(xa, xb):
    return abs(xa - xb) <= H - 0.2

# ---------------- greedy "trivial" pass: route nets one by one, cheapest first, no SAT ----------------
def greedy():
    chosen = {}; used = set(); order_ok = []
    def ordered(n, l, xa, xb):
        for m, (l2, xa2, xb2) in chosen.items():
            if l2 != l: continue
            if (xa - xa2) * (xb - xb2) <= 0 or abs(xa - xa2) < A.pitch - 1e-6 or abs(xb - xb2) < A.pitch - 1e-6: return False
        return True
    taken = set()
    # trivial-first: nets whose best option pair is short and straight
    cands = []
    for n in NETS:
        best = None
        for k1 in by[(n, 'U1')]:
            for k2 in by[(n, 'U2')]:
                o1, o2 = OPTS[k1], OPTS[k2]
                if o1['layer'] != o2['layer'] or not reach_ok(o1['xA'], o2['xB']): continue
                c = abs(o1['xA'] - o2['xB']) + o1['blen'] + o2['blen']
                if best is None or c < best[0]: best = (c, k1, k2)
        cands.append((best[0] if best else 1e9, n))
    cands.sort()
    for _, n in cands:
        ok = False
        pairs = sorted(((abs(OPTS[k1]['xA'] - OPTS[k2]['xB']) + OPTS[k1]['blen'] + OPTS[k2]['blen'], k1, k2)
                        for k1 in by[(n, 'U1')] for k2 in by[(n, 'U2')]
                        if OPTS[k1]['layer'] == OPTS[k2]['layer'] and reach_ok(OPTS[k1]['xA'], OPTS[k2]['xB'])))
        for c, k1, k2 in pairs:
            if confs[k1] & taken or confs[k2] & taken: continue
            l = OPTS[k1]['layer']
            if not ordered(n, l, OPTS[k1]['xA'], OPTS[k2]['xB']): continue
            chosen[n] = (l, OPTS[k1]['xA'], OPTS[k2]['xB']); taken |= {k1, k2}; ok = True; break
    return chosen

if A.greedy:
    ch = greedy()
    print('greedy (trivial-first, no lookahead): routed', len(ch), 'of', len(NETS))
    print('  ', sorted(short(n) for n in ch))
    sys.exit()

# ---------------- CP-SAT model ----------------
m = cp_model.CpModel()
x = [m.NewBoolVar(f'o{k}') for k in range(len(OPTS))]
for k in _drop: m.Add(x[k] == 0)
R = {n: m.NewBoolVar('R_' + short(n)) for n in NETS}
YM = A.ym; H1 = YM - YA; H2 = YB - YM
TG = {'DRAM_' + t for t in A.targets.split(',') if t}
LU = {n: m.NewBoolVar('LU4_' + short(n)) for n in NETS}         # upper-half layer (U1 option layer), 1 -> In4
LL = {n: m.NewBoolVar('LL4_' + short(n)) for n in NETS}         # lower-half layer (U2 option layer)
SW = {n: m.NewBoolVar('SW_' + short(n)) for n in NETS}          # swap via at (XM, YM)
XM = {n: m.NewIntVar(0, 20000, 'XM_' + short(n)) for n in NETS}
L = LU
XA = {n: m.NewIntVar(0, 20000, 'XA_' + short(n)) for n in NETS}
XB = {n: m.NewIntVar(0, 20000, 'XB_' + short(n)) for n in NETS}
for n in NETS:
    for side, X, key in (('U1', XA, 'xA'), ('U2', XB, 'xB')):
        ks = by[(n, side)]
        m.Add(sum(x[k] for k in ks) == R[n])
        m.Add(X[n] == sum(round(OPTS[k][key] * S) * x[k] for k in ks))
        LX = LU if side == 'U1' else LL
        for k in ks:
            m.Add(LX[n] == (1 if OPTS[k]['layer'] == 'I4' else 0)).OnlyEnforceIf(x[k])
    m.Add(SW[n] == 1).OnlyEnforceIf([LU[n], LL[n].Not()]); m.Add(SW[n] == 1).OnlyEnforceIf([LU[n].Not(), LL[n]])
    m.Add(LU[n] == LL[n]).OnlyEnforceIf(SW[n].Not())
    m.Add(SW[n] <= R[n])
    if n not in TG: m.Add(SW[n] == 0)
    for X1, X2, h in ((XA, XM, H1), (XM, XB, H2)):
        m.Add(X1[n] - X2[n] <= round((h - 0.1) * S)).OnlyEnforceIf(R[n]); m.Add(X2[n] - X1[n] <= round((h - 0.1) * S)).OnlyEnforceIf(R[n])
for a, b in CONF:
    m.AddBoolOr([x[a].Not(), x[b].Not()])

# pairwise order on same layer
act, bij = {}, {}
CVS = round(A.cvs * S)
actL, bijL = {}, {}
for i, j in itertools.combinations(NETS, 2):
    for half, LH, X1, X2, AC, BI in ((0, LU, XA, XM, act, bij), (1, LL, XM, XB, actL, bijL)):
        same = m.NewBoolVar('')
        m.Add(LH[i] == LH[j]).OnlyEnforceIf(same); m.Add(LH[i] != LH[j]).OnlyEnforceIf(same.Not())
        a = m.NewBoolVar(''); m.AddBoolAnd([R[i], R[j], same]).OnlyEnforceIf(a); m.AddBoolOr([R[i].Not(), R[j].Not(), same.Not()]).OnlyEnforceIf(a.Not())
        b = m.NewBoolVar('')
        m.Add(X1[j] - X1[i] >= P).OnlyEnforceIf([a, b]); m.Add(X2[j] - X2[i] >= P).OnlyEnforceIf([a, b])
        m.Add(X1[i] - X1[j] >= P).OnlyEnforceIf([a, b.Not()]); m.Add(X2[i] - X2[j] >= P).OnlyEnforceIf([a, b.Not()])
        AC[(i, j)] = a; BI[(i, j)] = b
    # swap vias are through: keep every other routed net's crossing of YM clear of them
    if i in TG or j in TG:
        for u, v in ((i, j), (j, i)):
            if u not in TG: continue
            z = m.NewBoolVar('')
            m.Add(XM[v] - XM[u] >= CVS).OnlyEnforceIf([SW[u], R[v], z]); m.Add(XM[u] - XM[v] >= CVS).OnlyEnforceIf([SW[u], R[v], z.Not()])

def left(i, j):    # literal "i left of j"
    return bij[(i, j)] if (i, j) in bij else bij[(j, i)].Not()
def actv(i, j): return act[(i, j)] if (i, j) in act else act[(j, i)]

# gap vias: side choice + reach + consistent order
for o, (ox, oy) in enumerate(GAPV):
    W = {}
    upper = oy < YM
    X1, X2, y1, y2 = (XA, XM, YA, YM) if upper else (XM, XB, YM, YB)
    AC, BI = (act, bij) if upper else (actL, bijL)
    for n in NETS:
        w = m.NewBoolVar('')
        dA, dB = oy - y1, y2 - oy
        m.Add(X1[n] <= round((ox - CV + dA) * S)).OnlyEnforceIf([R[n], w]); m.Add(X2[n] <= round((ox - CV + dB) * S)).OnlyEnforceIf([R[n], w])
        m.Add(X1[n] >= round((ox + CV - dA) * S)).OnlyEnforceIf([R[n], w.Not()]); m.Add(X2[n] >= round((ox + CV - dB) * S)).OnlyEnforceIf([R[n], w.Not()])
        W[n] = w
    for i, j in itertools.combinations(NETS, 2):
        a_ = AC[(i, j)]; li = BI[(i, j)]
        m.AddBoolOr([a_.Not(), W[i].Not(), W[j], li])
        m.AddBoolOr([a_.Not(), W[j].Not(), W[i], li.Not()])

# diff pairs: both or none, same layer, nothing between
for p, q in PAIRS:
    P_, N_ = NETS[nid[p]], NETS[nid[q]]
    m.Add(R[P_] == R[N_]); m.Add(LU[P_] == LU[N_]).OnlyEnforceIf(R[P_]); m.Add(LL[P_] == LL[N_]).OnlyEnforceIf(R[P_])
    for k in NETS:
        if k in (P_, N_): continue
        z = m.NewBoolVar('')
        m.AddBoolAnd([actv(P_, k), actv(N_, k)]).OnlyEnforceIf(z)
        m.Add(left(P_, k) == left(N_, k)).OnlyEnforceIf(z)
        z2 = m.NewBoolVar('')
        def leftL(i, j): return bijL[(i, j)] if (i, j) in bijL else bijL[(j, i)].Not()
        def actL_(i, j): return actL[(i, j)] if (i, j) in actL else actL[(j, i)]
        m.AddBoolAnd([actL_(P_, k), actL_(N_, k)]).OnlyEnforceIf(z2)
        m.Add(leftL(P_, k) == leftL(N_, k)).OnlyEnforceIf(z2)

# lanes
lane_ok = []
for lane in (LANE0, LANE1):
    ns = [NETS[nid[s]] for s in lane]
    if A.lanes == 'strict':
        lv = m.NewBoolVar('')
        for n in ns: m.Add(LU[n] == lv).OnlyEnforceIf(R[n])
    c = m.NewBoolVar('');
    for n in ns: m.AddImplication(c, R[n])
    lane_ok.append(c)
pair_ok = []
for p, q in PAIRS:
    pair_ok.append(R[NETS[nid[p]]])

KEEP = []
if A.keep:
    K_ = pg.read_json(A.keep); KEEP = K_['routed']
    for n in KEEP:
        m.Add(R[n] == 1); m.AddHint(R[n], 1); m.AddHint(LU[n], 1 if K_['layer'][n] == 'I4' else 0)
    if 'sel_key' in K_:
        keys = {tuple(map(str, kk)) for kk in K_['sel_key']}
        for k, o in enumerate(OPTS):
            kk = (o['net'], o['side'], o['layer'], str(o.get('xA', o.get('xB'))), str([list(v) for v in o['vias']]))
            if kk in keys: m.AddHint(x[k], 1)
for n in NETS:
    if n not in KEEP and n not in TG: m.Add(R[n] == 0)
blen = sum(round((OPTS[k]['blen'] + 0.3 * OPTS[k]['ilen']) * 10) * x[k] for k in range(len(OPTS)))
m.Maximize(10000 * sum(R.values()) + 3000 * sum(pair_ok) + 20000 * sum(lane_ok) - blen - 300 * sum(SW.values()))

sv = cp_model.CpSolver(); sv.parameters.max_time_in_seconds = A.time; sv.parameters.num_workers = 8
t0 = time.time(); st = sv.Solve(m)
print('status', sv.StatusName(st), 'time %.1fs' % (time.time() - t0), 'bound', sv.BestObjectiveBound(), 'obj', sv.ObjectiveValue())
if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
    routed = [n for n in NETS if sv.Value(R[n])]
    sel = [k for k in range(len(OPTS)) if sv.Value(x[k])]
    print('routed', len(routed), 'of', len(NETS), ' lanes complete', [sv.Value(c) for c in lane_ok], ' pairs', [sv.Value(c) for c in pair_ok])
    print('unrouted:', sorted(short(n) for n in NETS if n not in routed))
    LAYOF = {n: ('I4' if sv.Value(LU[n]) else 'I1') for n in routed}; LAYL = {n: ('I4' if sv.Value(LL[n]) else 'I1') for n in routed}
    print('swaps', sorted(short(n) for n in routed if sv.Value(SW[n])))
    pg.write_json(A.out, {'sel': sel, 'routed': routed, 'XA': {n: sv.Value(XA[n]) / S for n in routed}, 'XB': {n: sv.Value(XB[n]) / S for n in routed},
               'layer': LAYOF, 'layer_lo': LAYL, 'XM': {n: sv.Value(XM[n]) / S for n in routed}, 'YM': YM,
               'swap': [n for n in routed if sv.Value(SW[n])]})
