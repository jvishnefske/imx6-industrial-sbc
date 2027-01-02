"""CP-SAT: maximum routable DDR nets under <=2 vias, monotone, planar-per-layer gap, local geometric conflicts.
usage: py_sat.sh solve.py [--lanes strict|relaxed] [--time 120] [--out sol.json]
"""
import itertools, collections, time
import satio as pg
from satsolve import GAPV, LANE0, LANE1, PAIRS, S, new_model, parser, setup, short
from ortools.sat.python import cp_model

ap = parser()
A = ap.parse_args()

T = setup(A)
OPTS, CONF, YA, YB, NETS, by, nid = T.opts, T.conf, T.ya, T.yb, T.nets, T.by, T.nid
CV, P, H = A.cv, T.p, T.h   # CV: track centre to gap-via centre (B: 0.1 hole r + 0.2 hole clr + 0.045 hw; A: 0.05+0.15+0.038)

# ---------------- CP-SAT model ----------------
m, x, R = new_model(cp_model, T)
L = {n: m.NewBoolVar('L4_' + short(n)) for n in NETS}          # 1 -> In4
XA = {n: m.NewIntVar(0, 20000, 'XA_' + short(n)) for n in NETS}
XB = {n: m.NewIntVar(0, 20000, 'XB_' + short(n)) for n in NETS}
for n in NETS:
    for side, X, key in (('U1', XA, 'xA'), ('U2', XB, 'xB')):
        ks = by[(n, side)]
        m.Add(sum(x[k] for k in ks) == R[n])
        m.Add(X[n] == sum(round(OPTS[k][key] * S) * x[k] for k in ks))
        for k in ks:
            m.Add(L[n] == (1 if OPTS[k]['layer'] == 'I4' else 0)).OnlyEnforceIf(x[k])
    m.Add(XA[n] - XB[n] <= round((H - 0.2) * S)).OnlyEnforceIf(R[n])
    m.Add(XB[n] - XA[n] <= round((H - 0.2) * S)).OnlyEnforceIf(R[n])
for a, b in CONF:
    m.AddBoolOr([x[a].Not(), x[b].Not()])

# pairwise order on same layer
act, bij = {}, {}
for i, j in itertools.combinations(NETS, 2):
    same = m.NewBoolVar('')
    m.Add(L[i] == L[j]).OnlyEnforceIf(same); m.Add(L[i] != L[j]).OnlyEnforceIf(same.Not())
    a = m.NewBoolVar(''); m.AddBoolAnd([R[i], R[j], same]).OnlyEnforceIf(a); m.AddBoolOr([R[i].Not(), R[j].Not(), same.Not()]).OnlyEnforceIf(a.Not())
    b = m.NewBoolVar('')                       # b: i left of j
    m.Add(XA[j] - XA[i] >= P).OnlyEnforceIf([a, b]); m.Add(XB[j] - XB[i] >= P).OnlyEnforceIf([a, b])
    m.Add(XA[i] - XA[j] >= P).OnlyEnforceIf([a, b.Not()]); m.Add(XB[i] - XB[j] >= P).OnlyEnforceIf([a, b.Not()])
    act[(i, j)] = a; bij[(i, j)] = b

def left(i, j):    # literal "i left of j"
    return bij[(i, j)] if (i, j) in bij else bij[(j, i)].Not()
def actv(i, j): return act[(i, j)] if (i, j) in act else act[(j, i)]

# gap vias: side choice + reach + consistent order
for o, (ox, oy) in enumerate(GAPV):
    W = {}
    for n in NETS:
        w = m.NewBoolVar('')
        dA, dB = oy - YA, YB - oy
        m.Add(XA[n] <= round((ox - CV + dA) * S)).OnlyEnforceIf([R[n], w]); m.Add(XB[n] <= round((ox - CV + dB) * S)).OnlyEnforceIf([R[n], w])
        m.Add(XA[n] >= round((ox + CV - dA) * S)).OnlyEnforceIf([R[n], w.Not()]); m.Add(XB[n] >= round((ox + CV - dB) * S)).OnlyEnforceIf([R[n], w.Not()])
        W[n] = w
    for i, j in itertools.combinations(NETS, 2):
        m.AddImplication(actv(i, j), actv(i, j))  # noop keeps structure clear
        m.AddBoolOr([actv(i, j).Not(), W[i].Not(), W[j], left(i, j)])       # i west, j east -> i left of j
        m.AddBoolOr([actv(i, j).Not(), W[j].Not(), W[i], left(j, i)])

# diff pairs: both or none, same layer, nothing between
for p, q in PAIRS:
    P_, N_ = NETS[nid[p]], NETS[nid[q]]
    m.Add(R[P_] == R[N_]); m.Add(L[P_] == L[N_]).OnlyEnforceIf(R[P_])
    for k in NETS:
        if k in (P_, N_): continue
        z = m.NewBoolVar('')
        m.AddBoolAnd([actv(P_, k), actv(N_, k)]).OnlyEnforceIf(z)
        m.Add(left(P_, k) == left(N_, k)).OnlyEnforceIf(z)

# lanes
lane_ok = []
for lane in (LANE0, LANE1):
    ns = [NETS[nid[s]] for s in lane]
    if A.lanes == 'strict':
        lv = m.NewBoolVar('')
        for n in ns: m.Add(L[n] == lv).OnlyEnforceIf(R[n])
    c = m.NewBoolVar('');
    for n in ns: m.AddImplication(c, R[n])
    lane_ok.append(c)
pair_ok = []
for p, q in PAIRS:
    pair_ok.append(R[NETS[nid[p]]])

blen = sum(round((OPTS[k]['blen'] + 0.3 * OPTS[k]['ilen']) * 10) * x[k] for k in range(len(OPTS)))
m.Maximize(10000 * sum(R.values()) + 3000 * sum(pair_ok) + 20000 * sum(lane_ok) - blen)

sv = cp_model.CpSolver(); sv.parameters.max_time_in_seconds = A.time; sv.parameters.num_workers = 8
t0 = time.time(); st = sv.Solve(m)
print('status', sv.StatusName(st), 'time %.1fs' % (time.time() - t0), 'bound', sv.BestObjectiveBound(), 'obj', sv.ObjectiveValue())
if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
    routed = [n for n in NETS if sv.Value(R[n])]
    sel = [k for k in range(len(OPTS)) if sv.Value(x[k])]
    print('routed', len(routed), 'of', len(NETS), ' lanes complete', [sv.Value(c) for c in lane_ok], ' pairs', [sv.Value(c) for c in pair_ok])
    print('unrouted:', sorted(short(n) for n in NETS if n not in routed))
    lay = collections.Counter(('I4' if sv.Value(L[n]) else 'I1') for n in routed); print('layers', dict(lay))
    pg.write_json(A.out, {'sel': sel, 'routed': routed, 'XA': {n: sv.Value(XA[n]) / S for n in routed}, 'XB': {n: sv.Value(XB[n]) / S for n in routed},
                          'layer': {n: ('I4' if sv.Value(L[n]) else 'I1') for n in routed}})
