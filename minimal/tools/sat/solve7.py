"""v7: layers I1/I4 (+F for A/C/CTL options present in opts), F-only gap obstacles (top-side pads),
F/In1 cross-layer separation >= RREF (reference rule), --keep sol.json pins those nets routed (lexicographic).
CP-SAT: maximum routable DDR nets under <=2 vias, monotone, planar-per-layer gap, local geometric conflicts.
usage: py_sat.sh solve.py [--lanes strict|relaxed] [--time 120] [--out sol.json]
"""
import sys, itertools, collections, argparse, time, math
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
ap.add_argument('--keep', default=None)               # solution whose routed nets must stay routed (+ used as hint)
ap.add_argument('--rref', type=float, default=0.30)   # F.Cu vs In1 centreline separation
ap.add_argument('--soft_ref', action='store_true')    # reference rule as penalty instead of hard
ap.add_argument('--targets', default=None)            # comma list: only these extra nets may be newly routed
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
LAYS = ('I1', 'I4', 'F')
HASL = {n: {l for l in LAYS if any(OPTS[k]['layer'] == l for k in by[(n, 'U1')]) and any(OPTS[k]['layer'] == l for k in by[(n, 'U2')])} for n in NETS}
LV = {n: {l: m.NewBoolVar(f'L{l}_' + short(n)) for l in HASL[n]} for n in NETS}
XA = {n: m.NewIntVar(0, 20000, 'XA_' + short(n)) for n in NETS}
XB = {n: m.NewIntVar(0, 20000, 'XB_' + short(n)) for n in NETS}
for n in NETS:
    for side, X, key in (('U1', XA, 'xA'), ('U2', XB, 'xB')):
        ks = by[(n, side)]
        m.Add(sum(x[k] for k in ks) == R[n])
        m.Add(X[n] == sum(round(OPTS[k][key] * S) * x[k] for k in ks))
        for k in ks:
            if OPTS[k]['layer'] in LV[n]: m.AddImplication(x[k], LV[n][OPTS[k]['layer']])
            else: m.Add(x[k] == 0)
    m.Add(sum(LV[n].values()) == R[n])
    m.Add(XA[n] - XB[n] <= round((H - 0.2) * S)).OnlyEnforceIf(R[n])
    m.Add(XB[n] - XA[n] <= round((H - 0.2) * S)).OnlyEnforceIf(R[n])
for a, b in CONF:
    m.AddBoolOr([x[a].Not(), x[b].Not()])

# pairwise order on same layer
act, bij = {}, {}
PF = round(A.rref * S)
EF = {}; refpen = []
def both(u, v):
    z = m.NewBoolVar(''); m.AddBoolAnd([u, v]).OnlyEnforceIf(z); m.AddBoolOr([u.Not(), v.Not()]).OnlyEnforceIf(z.Not()); return z
for i, j in itertools.combinations(NETS, 2):
    es = [both(LV[i][l], LV[j][l]) for l in LAYS if l in LV[i] and l in LV[j]]
    a = m.NewBoolVar('')
    if es: m.AddMaxEquality(a, es)
    else: m.Add(a == 0)
    if 'F' in LV[i] and 'F' in LV[j]: EF[(i, j)] = es[[l for l in LAYS if l in LV[i] and l in LV[j]].index('F')]
    cs = []
    if 'F' in LV[i] and 'I1' in LV[j]: cs.append(both(LV[i]['F'], LV[j]['I1']))
    if 'I1' in LV[i] and 'F' in LV[j]: cs.append(both(LV[i]['I1'], LV[j]['F']))
    c = m.NewBoolVar('')
    if cs: m.AddMaxEquality(c, cs)
    else: m.Add(c == 0)
    b = m.NewBoolVar('')                       # b: i left of j
    m.Add(XA[j] - XA[i] >= P).OnlyEnforceIf([a, b]); m.Add(XB[j] - XB[i] >= P).OnlyEnforceIf([a, b])
    m.Add(XA[i] - XA[j] >= P).OnlyEnforceIf([a, b.Not()]); m.Add(XB[i] - XB[j] >= P).OnlyEnforceIf([a, b.Not()])
    if cs:
        if A.soft_ref:
            v = m.NewBoolVar(''); refpen.append(v)
            m.Add(XA[j] - XA[i] >= PF).OnlyEnforceIf([c, b, v.Not()]); m.Add(XB[j] - XB[i] >= PF).OnlyEnforceIf([c, b, v.Not()])
            m.Add(XA[i] - XA[j] >= PF).OnlyEnforceIf([c, b.Not(), v.Not()]); m.Add(XB[i] - XB[j] >= PF).OnlyEnforceIf([c, b.Not(), v.Not()])
        else:
            m.Add(XA[j] - XA[i] >= PF).OnlyEnforceIf([c, b]); m.Add(XB[j] - XB[i] >= PF).OnlyEnforceIf([c, b])
            m.Add(XA[i] - XA[j] >= PF).OnlyEnforceIf([c, b.Not()]); m.Add(XB[i] - XB[j] >= PF).OnlyEnforceIf([c, b.Not()])
    ac = m.NewBoolVar(''); m.AddMaxEquality(ac, [a, c])
    act[(i, j)] = ac; bij[(i, j)] = b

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

# F-only gap obstacles: top-side pads between the cut lines (circle approx: half-diagonal + clr + hw)
G_ = pg.read_json('geo.json')
FOB = [(p['x'], p['y'], math.hypot(p['w'], p['h']) / 2 + 0.09 + 0.045) for p in G_['pads']
       if 'F' in p['lay'] and YA - 0.4 < p['y'] < YB + 0.4 and 88 < p['x'] < 116]
print('F gap obstacles', len(FOB))
for (ox, oy, cv) in FOB:
    W = {}
    for n in NETS:
        if 'F' not in LV[n]: continue
        w = m.NewBoolVar('')
        dA, dB = max(oy - YA, 0), max(YB - oy, 0)
        m.Add(XA[n] <= round((ox - cv + dA) * S)).OnlyEnforceIf([LV[n]['F'], w]); m.Add(XB[n] <= round((ox - cv + dB) * S)).OnlyEnforceIf([LV[n]['F'], w])
        m.Add(XA[n] >= round((ox + cv - dA) * S)).OnlyEnforceIf([LV[n]['F'], w.Not()]); m.Add(XB[n] >= round((ox + cv - dB) * S)).OnlyEnforceIf([LV[n]['F'], w.Not()])
        W[n] = w
    for (i, j), e in EF.items():
        if i in W and j in W:
            m.AddBoolOr([e.Not(), W[i].Not(), W[j], left(i, j)]); m.AddBoolOr([e.Not(), W[j].Not(), W[i], left(j, i)])

# diff pairs: both or none, same layer, nothing between
for p, q in PAIRS:
    P_, N_ = NETS[nid[p]], NETS[nid[q]]
    m.Add(R[P_] == R[N_])
    for l in LAYS:
        if l in LV[P_] and l in LV[N_]: m.Add(LV[P_][l] == LV[N_][l])
        elif l in LV[P_]: m.Add(LV[P_][l] == 0)
        elif l in LV[N_]: m.Add(LV[N_][l] == 0)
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
        for n in ns: m.Add(LV[n]['I4'] == lv).OnlyEnforceIf(R[n])
    c = m.NewBoolVar('');
    for n in ns: m.AddImplication(c, R[n])
    lane_ok.append(c)
pair_ok = []
for p, q in PAIRS:
    pair_ok.append(R[NETS[nid[p]]])

KEEP = []
if A.keep:
    K_ = pg.read_json(A.keep); KEEP = K_['routed']
    for n in KEEP: m.Add(R[n] == 1)
    for n in KEEP:
        m.AddHint(R[n], 1)
        l = K_['layer'][n]
        for l2, v in LV[n].items(): m.AddHint(v, 1 if l2 == l else 0)
    if 'sel_key' in K_:
        keys = {tuple(map(str, kk)) for kk in K_['sel_key']}
        for k, o in enumerate(OPTS):
            kk = (o['net'], o['side'], o['layer'], str(o.get('xA', o.get('xB'))), str([list(v) for v in o['vias']]))
            if kk in keys: m.AddHint(x[k], 1)
if A.targets:
    tg = {('DRAM_' + t) for t in A.targets.split(',')}
    for n in NETS:
        if n not in KEEP and n not in tg: m.Add(R[n] == 0)
blen = sum(round((OPTS[k]['blen'] + 0.3 * OPTS[k]['ilen']) * 10) * x[k] for k in range(len(OPTS)))
m.Maximize(10000 * sum(R.values()) + 3000 * sum(pair_ok) + 20000 * sum(lane_ok) - blen - 200 * sum(refpen) - 50 * sum(LV[n]['F'] for n in NETS if 'F' in LV[n]))

sv = cp_model.CpSolver(); sv.parameters.max_time_in_seconds = A.time; sv.parameters.num_workers = 8
t0 = time.time(); st = sv.Solve(m)
print('status', sv.StatusName(st), 'time %.1fs' % (time.time() - t0), 'bound', sv.BestObjectiveBound(), 'obj', sv.ObjectiveValue())
if st in (cp_model.OPTIMAL, cp_model.FEASIBLE):
    routed = [n for n in NETS if sv.Value(R[n])]
    sel = [k for k in range(len(OPTS)) if sv.Value(x[k])]
    print('routed', len(routed), 'of', len(NETS), ' lanes complete', [sv.Value(c) for c in lane_ok], ' pairs', [sv.Value(c) for c in pair_ok])
    print('unrouted:', sorted(short(n) for n in NETS if n not in routed))
    LAYOF = {n: [l for l, v in LV[n].items() if sv.Value(v)][0] for n in routed}
    lay = collections.Counter(LAYOF.values()); print('layers', dict(lay), ' F nets', sorted(short(n) for n in routed if LAYOF[n] == 'F'))
    if refpen: print('reference-rule violations (soft)', sum(sv.Value(v) for v in refpen))
    pg.write_json(A.out, {'sel': sel, 'routed': routed, 'XA': {n: sv.Value(XA[n]) / S for n in routed}, 'XB': {n: sv.Value(XB[n]) / S for n in routed},
               'layer': LAYOF, 'sel_key': [(OPTS[k]['net'], OPTS[k]['side'], OPTS[k]['layer'], str(OPTS[k].get('xA', OPTS[k].get('xB'))), str([list(v) for v in OPTS[k]['vias']])) for k in sel]})
