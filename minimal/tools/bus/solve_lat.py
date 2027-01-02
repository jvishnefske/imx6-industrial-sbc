"""Exact lattice router for the DDR U1<->U2 interface (CP-SAT, run with py_sat.sh).

Rows: fine 0.1 mm rows inside the two fan-out fields, coarse 0.5 mm bands across the gap.  One node per row per
net (monotone in y).  Fine step: vertical or 45 deg (dX in -1..1).  Band step: 45 deg first, then vertical
(|dX| <= 5).  Layer per step: B/I1/I4 in the fields, I1/I4 in the gap, never F.Cu.  Fixed copper is respected by
construction (lattice.py tables).  Net-to-net rules on the lattice (exact for 0.076/0.1 mm tracks, 0.09 clr):
  same layer, every node              : |dX| >= 2  (0.2 mm pitch)
  same layer, both 45 deg same way    : |dX| >= 3 at the step start (perpendicular >= 0.21 mm)
  via (0.35/0.15) vs any track         : |dX| >= 4,4,3,2 at row offsets 0..3 (hole clearance 0.2)
  via vs via                           : |dX| >= 5,5,5,4,3 at row offsets 0..4 (0.45 mm)
Vias only in via zones (below U1, above U2, U2 centre gap) and as VIPs at the balls.
Objective: nets with 3 vias >> total vias >> bends >> lateral movement.

usage: py_sat.sh solve_lat.py lat.json sol.json [--time S] [--win N] [--nets a,b] [--hint sol.json]
"""
import sys, argparse, collections, time
from ortools.sat.python import cp_model
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

ap = argparse.ArgumentParser()
ap.add_argument('lat'); ap.add_argument('out')
ap.add_argument('--time', type=float, default=600)
ap.add_argument('--win', type=int, default=20)
ap.add_argument('--hint')
ap.add_argument('--feas', action='store_true', help='stop at the first feasible solution')
ap.add_argument('--fix', help='solution json whose nets are pinned (x and layers)')
ap.add_argument('--workers', type=int, default=20)
ap.add_argument('--nets')
ap.add_argument('--allow3', default='', help='nets (short or full names) allowed a 3rd via; all others <= 2')
ap.add_argument('--midvia', action='store_true', help='allow layer swaps in a mid-gap via row (3-via nets)')
ap.add_argument('--gapB', default='', help='concession: nets allowed on B.Cu in the gap bands (needs BAND_LAYERS=B,.. lattice)')
ap.add_argument('--relax-escape', default='', help='concession: nets exempt from the B.Cu escape-length rule')
ap.add_argument('--gapF', default='', help='concession: A/C nets allowed on F.Cu (needs FCU=1 lattice)')
ap.add_argument('--maxvia', default='', help='concession: NET:K,... per-net via limit (overrides allow3)')
a = ap.parse_args()
L = pg.read_json(a.lat)
X0, Y0, ST, NX = L['X0'], L['Y0'], L['STEP'], L['NX']
G0, G1, BAND = L['GAP_Y0'], L['GAP_Y1'], L['BAND']
LAY = L.get('layers', ['B', 'I1', 'I4']); NL = len(LAY); FI = LAY.index('F') if 'F' in LAY else None
BANDL = set(L.get('band_layers', ['I1', 'I4'] + (['B'] if any(k.startswith('B,') for k in L['band']) else [])))
seg = {k: set(v) for k, v in L['seg'].items()}
via = {k: set(v) for k, v in L['via'].items()}
band = {k: set(v) for k, v in L['band'].items()}
BANDB = {k for k in L['band'] if k.startswith('B,')}
HASB = bool(BANDB)
term = L['term']; fixed_vip = {k: [tuple(p) for p in v] for k, v in L['fixed_vip'].items()}

# global node rows
ys = [round(Y0 + ST * r, 4) for r in range(int(round((G0 - Y0) / ST)) + 1)]
nb = int(round((G1 - G0) / BAND))
ys += [round(G0 + BAND * k, 4) for k in range(1, nb + 1)]
ys += [round(G1 + ST * r, 4) for r in range(1, int(round((128.6 - G1) / ST)) + 1)]
NJ = len(ys)
fine_r = [int(round((y - Y0) / ST)) for y in ys]            # lattice row index (valid for fine nodes)
is_band = [G0 - 1e-6 <= ys[j] < G1 - 1e-6 for j in range(NJ - 1)]   # step j -> j+1 is a coarse band
band_k = [int(round((ys[j] - G0) / BAND)) if is_band[j] else None for j in range(NJ - 1)]
maxstep = [5 if is_band[j] else 1 for j in range(NJ - 1)]
jidx = {y: j for j, y in enumerate(ys)}


def via_zone(y):
    return (109.85 <= y <= 110.95) or (121.45 <= y <= 121.95) or (124.35 <= y <= 126.45) or \
           (a.midvia and abs(y - 116.2) < 1e-6)


nets = sorted(term) if not a.nets else a.nets.split(',')
A3 = set(t for t in a.allow3.split(',') if t)
_full = lambda t: t if t.startswith('DRAM_') else 'DRAM_' + t
GB = {_full(t) for t in a.gapB.split(',') if t}
RX = {_full(t) for t in a.relax_escape.split(',') if t}
GF = {_full(t) for t in a.gapF.split(',') if t}
MV = {_full(t.split(':')[0]): int(t.split(':')[1]) for t in a.maxvia.split(',') if t}
ok = lambda c, n: c is None or c <= {n}

m = cp_model.CpModel()
X, LB, LI, DB, VB, DIR, DX = {}, {}, {}, {}, {}, {}, {}
ENDDIR, CORNER = {}, {}
span, dom, nvia = {}, {}, {}
t0 = time.time()
for n in nets:
    t = term[n]
    i1, i2 = t['i1'], t['i2']
    j1, j2 = jidx[round(Y0 + ST * t['r1'], 4)], jidx[round(Y0 + ST * t['r2'], 4)]
    span[n] = (j1, j2)
    cum = [0]
    for j in range(j1, j2):
        cum.append(cum[-1] + maxstep[j])
    tot = cum[-1]
    lo_w, hi_w = max(0, min(i1, i2) - a.win), min(NX - 1, max(i1, i2) + a.win)
    for q, j in enumerate(range(j1, j2 + 1)):
        lo = max(lo_w, i1 - cum[q], i2 - (tot - cum[q])); hi = min(hi_w, i1 + cum[q], i2 + (tot - cum[q]))
        if lo > hi:
            raise SystemExit(f'{n}: empty domain at node {j}')
        dom[n, j] = (lo, hi)
        X[n, j] = m.NewIntVar(lo, hi, '')
    m.Add(X[n, j1] == i1); m.Add(X[n, j2] == i2)
    for j in range(j1, j2):
        lb = [m.NewBoolVar('') for _ in range(NL)]; m.AddExactlyOne(lb)
        li = m.NewIntVar(0, NL - 1, ''); m.Add(li == sum(k * lb[k] for k in range(1, NL)))
        if FI is not None and n not in GF:
            m.Add(lb[FI] == 0)
        LB[n, j], LI[n, j] = lb, li
        lo, hi = dom[n, j]
        if is_band[j]:
            if n not in GB:
                m.Add(lb[0] == 0)
            dx = m.NewIntVar(-5, 5, ''); m.Add(dx == X[n, j + 1] - X[n, j])
            dneg, dzero, dpos = (m.NewBoolVar('') for _ in range(3)); m.AddExactlyOne([dneg, dzero, dpos])
            m.Add(dx <= -1).OnlyEnforceIf(dneg); m.Add(dx == 0).OnlyEnforceIf(dzero); m.Add(dx >= 1).OnlyEnforceIf(dpos)
            DIR[n, j] = (dneg, dzero, dpos); DX[n, j] = dx
            full = m.NewBoolVar('')
            m.AddLinearExpressionInDomain(dx, cp_model.Domain.FromValues([-5, 5])).OnlyEnforceIf(full)
            m.Add(dx <= 4).OnlyEnforceIf(full.Not()); m.Add(dx >= -4).OnlyEnforceIf(full.Not())
            eneg = m.NewBoolVar(''); epos = m.NewBoolVar('')
            m.AddBoolAnd([dneg, full]).OnlyEnforceIf(eneg); m.AddBoolOr([dneg.Not(), full.Not(), eneg])
            m.AddBoolAnd([dpos, full]).OnlyEnforceIf(epos); m.AddBoolOr([dpos.Not(), full.Not(), epos])
            ez = m.NewBoolVar(''); m.Add(eneg + ez + epos == 1)
            ENDDIR[n, j] = (eneg, ez, epos)
            cin = m.NewBoolVar(''); m.Add(cin >= dneg + dpos - full); CORNER[n, j] = cin
            k = band_k[j]
            allowl = [1, 2] + ([0] if n in GB else []) + ([FI] if (FI is not None and n in GF) else [])
            for l in range(NL):
                if l not in allowl:
                    m.Add(lb[l] == 0)
            bad = [(l, i, d) for l in allowl for i in range(lo, hi + 1) for d in range(-5, 6)
                   if not ok(band.get(f'{LAY[l]},{k},{i},{d}', None if LAY[l] in BANDL else {'*'}), n)]
            if bad:
                m.AddForbiddenAssignments([li, X[n, j], dx], bad)
        else:
            db = [m.NewBoolVar('') for _ in range(3)]; m.AddExactlyOne(db)
            m.Add(X[n, j + 1] - X[n, j] == db[2] - db[0])
            DIR[n, j] = tuple(db); DB[n, j] = db
            dv = m.NewIntVar(-1, 1, ''); m.Add(dv == db[2] - db[0]); DX[n, j] = dv
            r = fine_r[j]
            bad = [(l, i, d) for l in range(NL) for i in range(lo, hi + 1) for d in (-1, 0, 1)
                   if not (l == FI and n not in GF) and not ok(seg.get(f'{LAY[l]},{r},{i},{d}'), n)]
            if bad:
                m.AddForbiddenAssignments([li, X[n, j], dv], bad)
    # vias
    vl = []
    for j in range(j1 + 1, j2):
        pa, pb = LB[n, j - 1], LB[n, j]
        if is_band[j - 1] and is_band[j] or not via_zone(ys[j]):
            for l in range(NL):
                m.Add(pa[l] == pb[l])
            continue
        v = m.NewBoolVar(''); VB[n, j] = v
        for l in range(NL):
            m.Add(v >= pa[l] - pb[l])
        lo, hi = dom[n, j]; r = fine_r[j]
        good = [i for i in range(lo, hi + 1) if ok(via.get(f'{r},{i}'), n)]
        if not good:
            m.Add(v == 0)
        elif len(good) < hi - lo + 1:
            m.AddLinearExpressionInDomain(X[n, j], cp_model.Domain.FromValues(good)).OnlyEnforceIf(v)
        vl.append(v)
    vs = m.NewBoolVar(''); m.Add(vs >= 1 - LB[n, j1][0])
    if not ok(via.get(f"{fine_r[j1]},{i1}"), n):
        m.Add(vs == 0)
    ve = m.NewBoolVar('')
    if (i2, fine_r[j2]) in set(fixed_vip.get(n, [])):
        m.Add(ve == 1)
    else:
        m.Add(ve >= 1 - LB[n, j2 - 1][0])
        if not ok(via.get(f"{fine_r[j2]},{i2}"), n):
            m.Add(ve == 0)
    VB[n, j1], VB[n, j2] = vs, ve
    vl += [vs, ve]
    # B.Cu escape rule (check8): per end, total B.Cu <= 3.0 mm OR the part outside the ball field <= 1.5 mm.
    # Lengths in 0.01 mm: vertical fine step 10, 45 deg fine step 15 (>= 14.14, conservative).
    yent = (122.2 if Y0 + ST * t['r2'] < 125.0 else 127.0) - 0.175
    tot = {1: [], 2: []}; out_ = {1: [], 2: []}
    for j in range(j1, j2):
        if is_band[j]:
            continue
        lb0 = LB[n, j][0]
        dg = m.NewBoolVar(''); m.Add(dg >= lb0 + DIR[n, j][0] + DIR[n, j][2] - 1)
        e = 1 if ys[j] < 116 else 2
        term_ = 10 * lb0 + 5 * dg
        tot[e].append(term_)
        if (e == 1 and ys[j] >= 109.775 - 1e-6) or (e == 2 and ys[j + 1] <= yent + 1e-6):
            out_[e].append(term_)
    for e in ((1, 2) if n not in RX else ()):
        c = m.NewBoolVar('')
        m.Add(sum(tot[e]) <= 300).OnlyEnforceIf(c)
        m.Add(sum(out_[e]) <= 150).OnlyEnforceIf(c.Not())
    nv = m.NewIntVar(0, 8, ''); m.Add(nv == sum(vl)); nvia[n] = nv
    m.Add(nv <= MV.get(n, 3 if (n in A3 or n.replace('DRAM_', '') in A3) else 2))
print('per-net built', round(time.time() - t0, 1), 's', file=sys.stderr, flush=True)

TV = {0: 4, 1: 4, 2: 3, 3: 2}
TVV = {0: 5, 1: 5, 2: 5, 3: 4, 4: 3}    # hole clearance: 0.075 + 0.2 + 0.175 = 0.45 mm centre-centre
lt_ = {}
def LT(n, q, j):
    if (n, q, j) not in lt_:
        b = m.NewBoolVar('')
        m.Add(X[n, j] <= X[q, j]).OnlyEnforceIf(b); m.Add(X[n, j] >= X[q, j]).OnlyEnforceIf(b.Not())
        lt_[n, q, j] = b
    return lt_[n, q, j]

npr = 0
for ai in range(len(nets)):
    for bi in range(ai + 1, len(nets)):
        n, q = nets[ai], nets[bi]
        jl, jh = max(span[n][0], span[q][0]), min(span[n][1], span[q][1])
        for j in range(jl, jh + 1):
            (lo1, hi1), (lo2, hi2) = dom[n, j], dom[q, j]
            if lo1 > hi2 + 5 or lo2 > hi1 + 5:
                continue
            npr += 1
            lt = LT(n, q, j)
            if j < jh and not (lo1 > hi2 + 3 or lo2 > hi1 + 3):
                same = m.NewBoolVar('')
                prods = []
                for l in range(NL):
                    p = m.NewBoolVar('')
                    m.AddBoolAnd([LB[n, j][l], LB[q, j][l]]).OnlyEnforceIf(p)
                    m.AddBoolOr([LB[n, j][l].Not(), LB[q, j][l].Not(), p])
                    prods.append(p)
                m.AddBoolOr(prods).OnlyEnforceIf(same)
                for p in prods:
                    m.AddImplication(p, same)
                for jj in (j, j + 1):
                    m.Add(X[q, jj] - X[n, jj] >= 2).OnlyEnforceIf([same, lt])
                    m.Add(X[n, jj] - X[q, jj] >= 2).OnlyEnforceIf([same, lt.Not()])
                for di in (0, 2):
                    m.Add(X[q, j] - X[n, j] >= 3).OnlyEnforceIf([same, lt, DIR[n, j][di], DIR[q, j][di]])
                    m.Add(X[n, j] - X[q, j] >= 3).OnlyEnforceIf([same, lt.Not(), DIR[n, j][di], DIR[q, j][di]])
            if FI is not None and j < jh and (n in GF or q in GF):
                for (u, w, sg) in ((n, q, 1), (q, n, -1)):
                    if u not in GF:
                        continue
                    ul = lt if sg == 1 else lt.Not()
                    fb = m.NewBoolVar('')
                    m.AddBoolAnd([LB[u, j][FI], LB[w, j][1]]).OnlyEnforceIf(fb)
                    m.AddBoolOr([LB[u, j][FI].Not(), LB[w, j][1].Not(), fb])
                    for jj in (j, j + 1):
                        m.Add(X[w, jj] - X[u, jj] >= 4).OnlyEnforceIf([fb, ul])
                        m.Add(X[u, jj] - X[w, jj] >= 4).OnlyEnforceIf([fb, ul.Not()])
            for (u, w, sg) in ((n, q, 1), (q, n, -1)):
                v = VB.get((u, j))
                if v is None:
                    continue
                ul = lt if sg == 1 else lt.Not()
                lou, hiu = dom[u, j]
                for k, T in TV.items():
                    for jj in {j - k, j + k}:
                        if span[w][0] <= jj <= span[w][1] and 0 <= jj < NJ:
                            low, hiw = dom[w, jj]
                            if low > hiu + T or lou > hiw + T:
                                continue
                            m.Add(X[w, jj] - X[u, j] >= T).OnlyEnforceIf([v, ul])
                            m.Add(X[u, j] - X[w, jj] >= T).OnlyEnforceIf([v, ul.Not()])
                for k, T in TVV.items():
                    for jj in {j - k, j + k}:
                        v2 = VB.get((w, jj))
                        if v2 is None:
                            continue
                        m.Add(X[w, jj] - X[u, j] >= T).OnlyEnforceIf([v, v2, ul])
                        m.Add(X[u, j] - X[w, jj] >= T).OnlyEnforceIf([v, v2, ul.Not()])
# differential pairs: same layer and 0.2..0.3 mm apart (nothing can sit between) across the whole gap
PAIRS = [('DRAM_DQS0_P', 'DRAM_DQS0_N'), ('DRAM_DQS1_P', 'DRAM_DQS1_N'), ('DRAM_CLK1_P', 'DRAM_CLK1_N')]
for P, N in PAIRS:
    if P not in span or N not in span:
        continue
    jl, jh = max(span[P][0], span[N][0]), min(span[P][1], span[N][1])
    for j in range(jl, jh):
        if not (G0 - 1e-6 <= ys[j] and ys[j + 1] <= G1 + 1e-6):
            continue                      # coupled across the gap; uncoupled breakout inside the fields (vias)
        for l in range(NL):
            m.Add(LB[P, j][l] == LB[N, j][l])
        for jj in (j, j + 1):
            d = m.NewIntVar(-3, 3, ''); m.Add(d == X[P, jj] - X[N, jj])
            ad = m.NewIntVar(0, 3, ''); m.AddAbsEquality(ad, d); m.Add(ad >= 2)
print('pair-nodes', npr, 'built', round(time.time() - t0, 1), 's', file=sys.stderr, flush=True)

terms = []
n3 = {}
for n in nets:
    b = m.NewBoolVar(''); m.Add(nvia[n] <= 2).OnlyEnforceIf(b.Not()); n3[n] = b
    terms += [1000000 * b, 10000 * nvia[n]]
    j1, j2 = span[n]
    for j in range(j1, j2):
        ab = m.NewIntVar(0, 5, ''); m.AddAbsEquality(ab, DX[n, j]); terms.append(ab)
        if (n, j) in CORNER:
            terms.append(20 * CORNER[n, j])                         # corner inside a partial band move
        if j + 1 < j2:
            bd = m.NewBoolVar('')
            e = ENDDIR.get((n, j), DIR[n, j])
            for d in range(3):
                m.Add(bd >= e[d] - DIR[n, j + 1][d])
            terms.append(20 * bd)                                   # corner between steps
m.Minimize(sum(terms))
if a.fix:
    Fx = pg.read_json(a.fix)
    for n, p in Fx['nets'].items():
        if n not in span:
            continue
        j1 = pg.bounded(p['j1'], 0, NJ - 1)
        for q, j in enumerate(range(j1, pg.bounded(p['j2'], 0, NJ - 1) + 1)):
            m.Add(X[n, j] == p['x'][q])
            if j < p['j2']:
                l = LAY.index(p['layer'][q])
                m.Add(LB[n, j][l] == 1)
if a.hint:
    H = pg.read_json(a.hint)
    for n, p in H['nets'].items():
        j1 = pg.bounded(p['j1'], 0, NJ - 1)
        for j, i in zip(range(j1, pg.bounded(p['j2'], 0, NJ - 1) + 1), p['x']):
            if (n, j) in X:
                m.AddHint(X[n, j], i)
pr = m.Proto()
print('model', len(pr.variables), 'vars', len(pr.constraints), 'constraints', file=sys.stderr, flush=True)
s = cp_model.CpSolver(); s.parameters.max_time_in_seconds = a.time; s.parameters.num_workers = a.workers
if a.feas:
    s.parameters.stop_after_first_solution = True


class CB(cp_model.CpSolverSolutionCallback):
    def __init__(self): super().__init__(); self.k = 0
    def on_solution_callback(self):
        self.k += 1
        print(f'  sol {self.k} obj {self.ObjectiveValue():.0f} bound {self.BestObjectiveBound():.0f} t {self.WallTime():.0f}s',
              file=sys.stderr, flush=True)


st = s.Solve(m, CB())
print('status', s.StatusName(st), 'time', round(s.WallTime(), 1), file=sys.stderr)
if st not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
    sys.exit(1)
out = dict(status=s.StatusName(st), obj=s.ObjectiveValue(), bound=s.BestObjectiveBound(), time=s.WallTime(),
           ys=ys, nets={})
for n in nets:
    j1, j2 = span[n]
    out['nets'][n] = dict(j1=j1, j2=j2, x=[s.Value(X[n, j]) for j in range(j1, j2 + 1)],
                          layer=[LAY[[s.Value(b) for b in LB[n, j]].index(1)] for j in range(j1, j2)],
                          vias=[j for j in range(j1, j2 + 1) if (n, j) in VB and s.Value(VB[n, j])],
                          nvia=s.Value(nvia[n]))
pg.write_json(a.out, out)
h = collections.Counter(v['nvia'] for v in out['nets'].values())
print('routed', len(out['nets']), 'via histogram', dict(sorted(h.items())), file=sys.stderr)
