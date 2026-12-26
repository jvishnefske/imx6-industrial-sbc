"""LP geometry optimizer: continuous coordinates for a fixed routing topology (run with py_sat.sh, GLOP).

Step classes are preserved (vertical stays vertical, full 45 deg stays full, only partial gap-band moves vary), so
the LP can never add a corner: it redistributes / removes partial moves, centres runs and balances lengths.

Topology is taken from a lattice solution (solve_lat.py): per net the layer of every step, the direction sign of
every step (left / vertical / right), the left-right order of nets on each layer at every row, and the vias.
The LP then chooses the actual x of every node (and via) continuously.

Why it is exact and linear: between two rows dy apart a lateral move |dx| <= dy is built as one 45 deg segment
followed by one vertical segment ("45 deg first").  Its length is dy + (sqrt2-1)|dx|.  With the direction sign
fixed per step, |dx| is linear, so the 45 deg limit, path length and all spacings are linear constraints:
  0 <= sign*dx <= dy                                    (vertical/45 deg only, monotone)
  lo_j <= x_j, x_j+1 <= hi_j                           (exact swept-box bounds from geom_prep.py)
  x_m - x_n >= p      at both ends of a shared step     (p = (w_n+w_m)/2 + 0.09, same layer, neighbours)
  x_m - x_n >= p*sqrt2 at the start if both run 45 deg the same way (perpendicular spacing)
  |x_m(y') - x_v| >= sqrt(R^2 - dy^2)                   via keep-out (R = 0.275 + w/2 tracks, 0.45 vias)
Objective (lexicographic, also reported weighted):
  1. minimise the max path length within each matched group (epigraph t_g >= L_n)
  2. then  sum |dx|  (taut)  +  sum |slope change|  (no jogs / zig-zags)  +  spacing below 0.2 mm in the gap
     +  pair-pitch deviation (DQS/CLK at 0.25 mm, 0.354 mm horizontal on shared 45 deg runs)

usage: py_sat.sh geomopt.py lat_sol.json bounds.json out_sol.json [--weighted]
"""
import json, os, sys, math, collections, time, argparse
from ortools.linear_solver import pywraplp
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

SQ2 = math.sqrt(2)
CLR = 0.09
GROUPS = {
    'lane0': ['D0', 'D1', 'D2', 'D3', 'D4', 'D5', 'D6', 'D7', 'DQM0', 'DQS0_P', 'DQS0_N'],
    'lane1': ['D8', 'D9', 'D10', 'D11', 'D12', 'D13', 'D14', 'D15', 'DQM1', 'DQS1_P', 'DQS1_N'],
    'addr_cmd': ['A%d' % i for i in range(16)] + ['SDBA0', 'SDBA1', 'SDBA2', 'RAS_B', 'CAS_B', 'WE_B', 'CS0_B',
                                                  'SDODT0', 'SDCKE0', 'CLK1_P', 'CLK1_N'],
}
PAIRS = [('DQS0_P', 'DQS0_N'), ('DQS1_P', 'DQS1_N'), ('CLK1_P', 'CLK1_N')]

ap = argparse.ArgumentParser()
ap.add_argument('sol', type=pg.path); ap.add_argument('bounds', type=pg.path); ap.add_argument('out', type=pg.path)
ap.add_argument('--weighted', action='store_true')
ap.add_argument('--g0', type=float, default=111.2); ap.add_argument('--g1', type=float, default=121.2)
a = ap.parse_args()
S = pg.read_json(a.sol); B = pg.read_json(a.bounds)
ys = S['ys']; X0, ST = 94.0, 0.1
G0, G1 = a.g0, a.g1
short = lambda n: n.replace('DRAM_', '')


def width(ya, yb):
    return 0.1 if (G0 - 1e-6 <= ya and yb <= G1 + 1e-6) else 0.076


nets = sorted(S['nets'])
P = {}
for n in nets:
    p = S['nets'][n]
    p['xs'] = [X0 + ST * i for i in p['x']]
    j1 = pg.bounded(p['j1'], 0, len(ys) - 1); j2 = pg.bounded(p['j2'], j1, len(ys) - 1)
    p['js'] = list(range(j1, j2 + 1))
    P[n] = p


def lat_len(p):
    L = 0.0
    for q in range(len(p['xs']) - 1):
        dy = ys[p['js'][q + 1]] - ys[p['js'][q]]
        L += dy + (SQ2 - 1) * abs(p['xs'][q + 1] - p['xs'][q])
    return L


def build(stage, fix_t=None):
    s = pywraplp.Solver.CreateSolver('GLOP')
    inf = s.infinity()
    x = {}; dxv = {}; ab = {}; Lexpr = {}
    for n in nets:
        p = P[n]; bd = B[n]
        for q, j in enumerate(p['js']):
            if q == 0 or q == len(p['js']) - 1:
                x[n, j] = s.NumVar(p['xs'][q], p['xs'][q], '')
            else:
                x[n, j] = s.NumVar(80, 130, '')
        L = 0
        for q in range(len(p['js']) - 1):
            j, j2 = p['js'][q], p['js'][q + 1]
            dy = ys[j2] - ys[j]
            sg = (p['xs'][q + 1] > p['xs'][q] + 1e-9) - (p['xs'][q + 1] < p['xs'][q] - 1e-9)
            d = x[n, j2] - x[n, j]
            latd = abs(p['xs'][q + 1] - p['xs'][q])
            if sg == 0:
                s.Add(d == 0)                                   # vertical stays vertical
            elif abs(latd - dy) < 1e-9:
                s.Add(sg * d == dy)                             # full 45 deg step stays full (no new corners)
            else:
                s.Add(sg * d >= 0); s.Add(sg * d <= dy)         # partial gap-band move: magnitude is free
            stp = bd['steps'][q]
            if len(stp) > 3 and stp[3] == 'pin':          # keep the exact lattice geometry of this step
                s.Add(x[n, j] == p['xs'][q]); s.Add(x[n, j2] == p['xs'][q + 1])
            else:
                lo, hi, w = stp[:3]
                s.Add(x[n, j] >= lo); s.Add(x[n, j] <= hi); s.Add(x[n, j2] >= lo); s.Add(x[n, j2] <= hi)
            ab[n, q] = sg * d if sg else 0
            dxv[n, q] = (sg, dy)
            L = L + dy + (SQ2 - 1) * (sg * d if sg else 0)
        # lateral excursion <= 2.0 mm beyond the terminals' x range (check8 allows 2.05)
        xa_, xb_ = p['xs'][0], p['xs'][-1]
        for j in p['js'][1:-1]:
            s.Add(x[n, j] >= min(xa_, xb_) - 2.0); s.Add(x[n, j] <= max(xa_, xb_) + 2.0)
        for j, (vlo, vhi) in bd['vias'].items():
            j = int(j)
            if (n, j) in x and 0 < p['js'].index(j) < len(p['js']) - 1:
                s.Add(x[n, j] >= vlo); s.Add(x[n, j] <= vhi)
        Lexpr[n] = L
    # neighbours on the same layer at each step
    bylay = collections.defaultdict(list)            # (j, layer) -> [(lattice x, net, q)]
    for n in nets:
        p = P[n]
        for q in range(len(p['js']) - 1):
            bylay[p['js'][q], p['layer'][q]].append((p['xs'][q], n, q))
    slack = []
    pair_dev = []
    pairset = {frozenset(('DRAM_' + a_, 'DRAM_' + b_)) for a_, b_ in PAIRS}
    ncon = 0
    for (j, l), lst in bylay.items():
        lst.sort()
        for (xa, n, qn), (xb, m, qm) in zip(lst, lst[1:]):
            pn, pm = P[n], P[m]
            j2 = pn['js'][qn + 1]
            wn = B[n]['steps'][qn][2]; wm = B[m]['steps'][qm][2]
            p0 = (wn + wm) / 2 + CLR
            sgn, _ = dxv[n, qn]; sgm, _ = dxv[m, qm]
            ispair = frozenset((n, m)) in pairset
            for jj in (j, j2):
                s.Add(x[m, jj] - x[n, jj] >= p0); ncon += 1
            if sgn != 0 and sgn == sgm:
                s.Add(x[m, j] - x[n, j] >= p0 * SQ2); ncon += 1
            if G0 - 1e-6 <= ys[j] and ys[j2] <= G1 + 1e-6:
                if ispair:
                    tgt = 0.25 * (SQ2 if (sgn != 0 and sgn == sgm) else 1.0)
                    e = s.NumVar(0, inf, ''); s.Add(e >= (x[m, j] - x[n, j]) - tgt); s.Add(e >= tgt - (x[m, j] - x[n, j]))
                    pair_dev.append(e)
                else:
                    e = s.NumVar(0, inf, ''); s.Add(e >= 0.2 - (x[m, j] - x[n, j])); slack.append(e)
    # vias vs other nets' nodes (any layer) and vs other vias
    nodes_at = collections.defaultdict(list)
    for n in nets:
        for q, j in enumerate(P[n]['js']):
            nodes_at[j].append((n, q))
    for n in nets:
        p = P[n]
        for jv in p['vias']:
            qv = p['js'].index(jv); xv = p['xs'][qv]; yv = ys[jv]
            for jj in range(max(0, jv - 5), min(len(ys), jv + 6)):
                dy = abs(ys[jj] - yv)
                for m, qm in nodes_at[jj]:
                    if m == n:
                        continue
                    is_via = jj in P[m]['vias']
                    wm = 0.1 if (G0 <= ys[jj] <= G1) else 0.076
                    R = 0.45 if is_via else 0.275 + wm / 2
                    if dy >= R:
                        continue
                    need = math.sqrt(R * R - dy * dy) + 0.003
                    xm = P[m]['xs'][qm]
                    if abs(xm - xv) < need - 1e-6:
                        need = abs(xm - xv) if abs(xm - xv) > 1e-6 else need   # keep lattice-feasible value
                    if xm > xv:
                        s.Add(x[m, jj] - x[n, jv] >= need)
                    elif xm < xv:
                        s.Add(x[n, jv] - x[m, jj] >= need)
                    ncon += 1
    # slope changes (jogs)
    jog = []
    for n in nets:
        p = P[n]
        for q in range(1, len(p['js']) - 1):
            ja, jb, jc = p['js'][q - 1], p['js'][q], p['js'][q + 1]
            s1 = (x[n, jb] - x[n, ja]) * (1.0 / (ys[jb] - ys[ja]))
            s2 = (x[n, jc] - x[n, jb]) * (1.0 / (ys[jc] - ys[jb]))
            e = s.NumVar(0, inf, ''); s.Add(e >= s2 - s1); s.Add(e >= s1 - s2); jog.append(e)
    lat = [ab[k] for k in ab if not isinstance(ab[k], int)]
    t = {}
    for g, mem in GROUPS.items():
        if not any('DRAM_' + mm in Lexpr for mm in mem):
            continue
        t[g] = s.NumVar(0, inf, '')
        for mname in mem:
            n = 'DRAM_' + mname
            if n in Lexpr:
                s.Add(t[g] >= Lexpr[n])
    tsum = sum(t.values())
    rest = 1.0 * sum(lat) + 0.5 * sum(jog) + 20.0 * sum(slack) + 20.0 * sum(pair_dev)
    if stage == 1:
        s.Minimize(tsum)
    elif stage == 2:
        s.Add(tsum <= fix_t + 1e-4)
        s.Minimize(rest)
    else:
        s.Minimize(10.0 * tsum + rest)
    return s, x, Lexpr, t, dict(lat=lat, jog=jog, slack=slack, pair=pair_dev), ncon


def evaluate(xval):
    Ls = {}; lat = 0.0; bends = 0
    for n in nets:
        p = P[n]; L = 0.0; prev = None
        for q in range(len(p['js']) - 1):
            j, j2 = p['js'][q], p['js'][q + 1]
            dx = xval[n, j2] - xval[n, j]; dy = ys[j2] - ys[j]
            L += dy + (SQ2 - 1) * abs(dx); lat += abs(dx)
        Ls[n] = L
        pts = path_pts(n, xval)
        dirs = []
        for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
            dd = (round((xb - xa) / max(1e-9, abs(yb - ya)), 3) if abs(yb - ya) > 1e-9 else 9)
            if not dirs or dirs[-1] != dd:
                dirs.append(dd)
        bends += max(0, len(dirs) - 1)
    gmax = {g: max(Ls['DRAM_' + m] for m in mem if 'DRAM_' + m in Ls) for g, mem in GROUPS.items()
            if any('DRAM_' + m in Ls for m in mem)}
    return Ls, gmax, lat, bends


def path_pts(n, xval):
    p = P[n]; pts = []
    for q in range(len(p['js']) - 1):
        j, j2 = p['js'][q], p['js'][q + 1]
        xa, xb, ya, yb = xval[n, j], xval[n, j2], ys[j], ys[j2]
        pts.append((xa, ya))
        if abs(xb - xa) > 1e-7 and abs(xb - xa) < (yb - ya) - 1e-7:
            pts.append((xb, ya + abs(xb - xa)))
    pts.append((xval[n, p['js'][-1]], ys[p['js'][-1]]))
    out = [pts[0]]
    for pnt in pts[1:]:
        if len(out) >= 2:
            (ax, ay), (bx, by) = out[-2], out[-1]
            if abs((bx - ax) * (pnt[1] - ay) - (by - ay) * (pnt[0] - ax)) < 1e-7:
                out[-1] = pnt; continue
        out.append(pnt)
    return out


t0 = time.time()
latx = {(n, j): P[n]['xs'][q] for n in nets for q, j in enumerate(P[n]['js'])}
before = evaluate(latx)
res = {}
if not a.weighted:
    s1, x, Lx, t, parts, ncon = build(1)
    st = s1.Solve(); assert st == pywraplp.Solver.OPTIMAL, f'stage1 status {st}'
    T1 = s1.Objective().Value()
    s2, x, Lx, t, parts, ncon = build(2, T1)
    st = s2.Solve(); assert st == pywraplp.Solver.OPTIMAL, f'stage2 status {st}'
    solver = s2
else:
    solver, x, Lx, t, parts, ncon = build(3)
    st = solver.Solve(); assert st == pywraplp.Solver.OPTIMAL
xval = {k: v.solution_value() for k, v in x.items()}
after = evaluate(xval)
el = time.time() - t0

out = dict(ys=ys, nets={}, stats={})
for n in nets:
    p = P[n]
    pts = path_pts(n, xval)
    # attach layers: walk steps and split polyline by step layer
    segs = []
    for q in range(len(p['js']) - 1):
        j, j2 = p['js'][q], p['js'][q + 1]
        xa, xb, ya, yb = xval[n, j], xval[n, j2], ys[j], ys[j2]
        l = p['layer'][q]
        if abs(xb - xa) > 1e-7 and abs(xb - xa) < (yb - ya) - 1e-7:
            mid = (xb, ya + abs(xb - xa))
            segs += [(l, (xa, ya), mid), (l, mid, (xb, yb))]
        else:
            segs.append((l, (xa, ya), (xb, yb)))
    vias = [(xval[n, j], ys[j]) for j in p['vias']]
    out['nets'][n] = dict(segs=segs, vias=vias)
skew = {}
for g, mem in GROUPS.items():
    Lg = {m: after[0]['DRAM_' + m] for m in mem if 'DRAM_' + m in after[0]}
    if not Lg:
        continue
    mx = max(Lg.values())
    skew[g] = {m: round(mx - L, 3) for m, L in sorted(Lg.items(), key=lambda kv: kv[1])}
out['stats'] = dict(
    lp_vars=solver.NumVariables(), lp_constraints=solver.NumConstraints(), seconds=round(el, 2),
    before=dict(group_max={g: round(v, 3) for g, v in before[1].items()}, lateral=round(before[2], 3), bends=before[3]),
    after=dict(group_max={g: round(v, 3) for g, v in after[1].items()}, lateral=round(after[2], 3), bends=after[3]),
    skew_deficit_mm=skew)
pg.write_json(a.out, out, indent=1)
print(json.dumps(out['stats'], indent=1))
