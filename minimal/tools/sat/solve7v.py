"""v7 variant V: like solve5 but the gap is split at YM; a target net may change layer (I1<->I4) at a via
(XM, YM) -> 3 vias. Upper half ordered on (XA, XM), lower half on (XM, XB). --keep pins nets routed (lexicographic).
CP-SAT: maximum routable DDR nets under <=2 vias, monotone, planar-per-layer gap, local geometric conflicts.
usage: py_sat.sh solve.py [--lanes strict|relaxed] [--time 120] [--out sol.json]
"""
import itertools, time
import satio as pg
from satsolve import GAPV, LANE0, LANE1, PAIRS, S, new_model, parser, setup, short
from ortools.sat.python import cp_model

ap = parser()
ap.add_argument('--keep', default=None)
ap.add_argument('--targets', default='')
ap.add_argument('--ym', type=float, default=115.8)
ap.add_argument('--cvs', type=float, default=0.32)   # swap via (0.35/0.15) centre to other-net track centre
A = ap.parse_args()

T = setup(A)
OPTS, CONF, YA, YB, NETS, by, nid = T.opts, T.conf, T.ya, T.yb, T.nets, T.by, T.nid
CV, P = A.cv, T.p   # CV: track centre to gap-via centre (B: 0.1 hole r + 0.2 hole clr + 0.045 hw; A: 0.05+0.15+0.038)

# ---------------- CP-SAT model ----------------
m, x, R = new_model(cp_model, T)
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
