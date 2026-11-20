"""v8 checker: v7 rules, plus
  - a track end anywhere inside its ball pad / via copper connects (snap radius 0.13 mm), as in KiCad;
  - the U2 end ball is read from the board (pin swaps move it);
  - 3 vias only where required: env REQ3 (comma, short names) lists nets the solver marked as needing 3 vias;
    any other net with >2 vias, or a REQ3 net with >3, is an error.
v7 checker: v5 rules, plus per-variant exceptions:
  F.Cu allowed for address/command/control nets (not D/DQM/DQS/CLK); each F.Cu DDR segment must have no In1 track
  centreline within 0.3 mm (reference rule). Nets listed in env SWAP (comma, short names) may use 2 inner layers and
  up to MAXV_SWAP (default 4) vias. usage: kpy.sh check7.py board [baseline_board]
v5 checker: also rejects horizontal segments, any angle other than 90/45 deg, and any backtracking in y
(including inside the U2 field).
Check routed DDR nets on a board: <=2 vias (incl. VIP), no F.Cu, B.Cu escape <=3 mm per end,
inner-layer path monotone in y (non-decreasing from U1 to U2) except the local B.Cu stub inside the U2 field,
single inner layer, connectivity U1 ball -> U2 ball.  usage: kpy.sh check.py board.kicad_pcb"""
import pcbnew, sys, json, collections, math
b = pcbnew.LoadBoard(sys.argv[1]); mm = pcbnew.ToMM
NETS = json.load(open('nets.json'))
LN = {pcbnew.F_Cu: 'F', pcbnew.In1_Cu: 'I1', pcbnew.In4_Cu: 'I4', pcbnew.B_Cu: 'B'}
base = pcbnew.LoadBoard(sys.argv[2]) if len(sys.argv) > 2 else None
BK = set()
if base:
    for t in base.GetTracks():
        BK.add((t.GetNetname(), t.GetClass(), t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y))
tr = collections.defaultdict(list); vi = collections.defaultdict(list)
for t in b.GetTracks():
    if (t.GetNetname(), t.GetClass(), t.GetStart().x, t.GetStart().y, t.GetEnd().x, t.GetEnd().y) in BK: continue
    n = t.GetNetname().split('/')[-1]
    if n not in NETS: continue
    if t.GetClass() == 'PCB_VIA': vi[n].append((round(mm(t.GetPosition().x), 3), round(mm(t.GetPosition().y), 3)))
    else: tr[n].append((LN.get(t.GetLayer(), '?'), mm(t.GetStart().x), mm(t.GetStart().y), mm(t.GetEnd().x), mm(t.GetEnd().y)))
import os
SWAP = {'DRAM_' + t for t in os.environ.get('REQ3', os.environ.get('SWAP', '')).split(',') if t}
MAXV_SWAP = int(os.environ.get('MAXV_SWAP', '3'))
# CONCESS (env, comma short names): nets routed with the "go for 50" concessions -- <=4 vias, B.Cu hop in the gap
# (counted as escape), relaxed escape-length rule, lateral excursion <= 5 mm.  Direction, monotonicity, layer and
# connectivity rules still apply.
CONC = {'DRAM_' + t for t in os.environ.get('CONCESS', '').split(',') if t}
U2B = {}
for fp_ in b.GetFootprints():
    if fp_.GetReference() == 'U2':
        for p_ in fp_.Pads():
            nn_ = p_.GetNetname().split('/')[-1]
            if nn_ in NETS: U2B[nn_] = (mm(p_.GetPosition().x), mm(p_.GetPosition().y))
DATA = ('DRAM_D', 'DRAM_DQM', 'DRAM_DQS', 'DRAM_CLK')
TPADS = collections.defaultdict(list)          # top-side resistor pads per DDR net: (x, y, half-w, half-h)
for fp_ in b.GetFootprints():
    if fp_.GetReference().startswith('R') and not fp_.IsFlipped():
        for p_ in fp_.Pads():
            bb = p_.GetBoundingBox()
            TPADS[p_.GetNetname().split('/')[-1]].append((mm(p_.GetPosition().x), mm(p_.GetPosition().y),
                                                         mm(bb.GetWidth()) / 2 + 1e-3, mm(bb.GetHeight()) / 2 + 1e-3))
I1ALL = [(mm(t.GetStart().x), mm(t.GetStart().y), mm(t.GetEnd().x), mm(t.GetEnd().y)) for t in b.GetTracks()
         if t.GetClass() == 'PCB_TRACK' and t.GetLayer() == pcbnew.In1_Cu]
I1NET = [(mm(t.GetStart().x), mm(t.GetStart().y), mm(t.GetEnd().x), mm(t.GetEnd().y), t.GetNetname().split('/')[-1])
         for t in b.GetTracks() if t.GetClass() == 'PCB_TRACK' and t.GetLayer() == pcbnew.In1_Cu]
def _ps(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay; L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / L2))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)
def _ss(a, c):
    (ax, ay, bx, by), (cx, cy, dx, dy) = a, c
    def o(p, q, r): return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    if o((ax, ay), (bx, by), (cx, cy)) * o((ax, ay), (bx, by), (dx, dy)) < 0 and o((cx, cy), (dx, dy), (ax, ay)) * o((cx, cy), (dx, dy), (bx, by)) < 0: return 0.0
    return min(_ps(ax, ay, cx, cy, dx, dy), _ps(bx, by, cx, cy, dx, dy), _ps(cx, cy, ax, ay, bx, by), _ps(dx, dy, ax, ay, bx, by))
fcu_mm = {}; refviol = 0
rows = []; bad = 0
for n, info in NETS.items():
    if n not in tr: continue
    segs = tr[n]; vias = vi[n]
    errs = []
    if len(vias) > (4 if n in CONC else MAXV_SWAP if n in SWAP else 2): errs.append(f'{len(vias)} vias' + ('' if n in SWAP or n in CONC else ' (3 not marked required)'))
    # terminator stubs: short F.Cu pad-to-via connections to a top-side resistor of the same net are component
    # connections, not routing.  They are exempt from the no-F.Cu rule but keep the In1 reference rule.
    def _is_stub(s_):
        if s_[0] != 'F' or math.dist(s_[1:3], s_[3:5]) > 0.6: return False
        ends = (s_[1:3], s_[3:5])
        on_pad = any(any(abs(e[0] - px) <= hw and abs(e[1] - py) <= hh for e in ends) for px, py, hw, hh in TPADS.get(n, []))
        on_via = any(any(math.dist(e, v) < 0.13 for e in ends) for v in vias)
        return on_pad and on_via
    stubs = [s_ for s_ in segs if _is_stub(s_)]
    for s_ in stubs:
        if any(_ss(s_[1:5], q[:4]) < 0.3 - 1e-6 for q in I1NET if q[4] != n): errs.append('terminator stub over other-net In1 track (<0.3 mm)'); refviol += 1; break
    segs = [s_ for s_ in segs if s_ not in stubs]
    lays = {s[0] for s in segs}
    if 'F' in lays:
        if n.startswith(DATA): errs.append('F.Cu used by data/strobe/clock net')
        for s_ in segs:
            if s_[0] != 'F': continue
            fcu_mm[n] = fcu_mm.get(n, 0) + math.dist(s_[1:3], s_[3:5])
            if any(_ss(s_[1:5], q[:4]) < 0.3 - 1e-6 for q in I1NET if q[4] != n): errs.append('F.Cu over In1 track (<0.3 mm)'); refviol += 1; break
    inner = lays & {'I1', 'I4', 'F'}
    if len(inner) != 1 and not ((n in SWAP or n in CONC) and len(inner) == 2 and ('F' not in inner or n in CONC)) and not (n in CONC and len(inner) == 0):
        errs.append(f'routing layers {sorted(inner)}')
    # B.Cu length per end (U1 end: y<116, U2 end: y>116)
    b1 = sum(math.dist(s[1:3], s[3:5]) for s in segs if s[0] == 'B' and max(s[2], s[4]) < 116)
    b2 = sum(math.dist(s[1:3], s[3:5]) for s in segs if s[0] == 'B' and min(s[2], s[4]) > 116)
    # escape rule: total B.Cu per end <= 3 mm, OR the part outside the ball field <= 1.5 mm
    def _clip(s, lo, hi):          # length of segment s inside lo < y < hi
        (x1, y1, x2, y2) = s[1:5]
        if abs(y2 - y1) < 1e-9: return math.dist((x1, y1), (x2, y2)) if lo < y1 < hi else 0.0
        t0, t1 = sorted(((lo - y1) / (y2 - y1), (hi - y1) / (y2 - y1)))
        t0, t1 = max(0.0, t0), min(1.0, t1)
        return max(0.0, t1 - t0) * math.dist((x1, y1), (x2, y2))
    yent = (122.2 if U2B.get(n, (0, info['U2'][2]))[1] < 125.0 else 127.0) - 0.175
    o1 = sum(_clip(s, 109.775, 116) for s in segs if s[0] == 'B' and max(s[2], s[4]) < 116)
    o2 = sum(_clip(s, 116, yent) for s in segs if s[0] == 'B' and min(s[2], s[4]) > 116)
    if n not in CONC and ((b1 > 3.0 + 1e-6 and o1 > 1.5 + 1e-6) or (b2 > 3.0 + 1e-6 and o2 > 1.5 + 1e-6)):
        errs.append(f'B.Cu escape {b1:.2f}/{b2:.2f} (outside field {o1:.2f}/{o2:.2f})')
    # direction rule: every segment vertical or 45 deg, never horizontal
    for s_ in segs:
        dx, dy = abs(s_[3] - s_[1]), abs(s_[4] - s_[2])
        if dy < 1e-4: errs.append(f'horizontal seg on {s_[0]} at y={s_[2]:.2f}'); break
        if dx > 1e-4 and abs(dx - dy) > 2e-3: errs.append(f'non-45 seg on {s_[0]} ({dx:.3f},{dy:.3f})'); break
    for s in segs:
        if s[0] in ('I1', 'I4') and abs(s[4] - s[2]) > 1e-6 and abs(s[3] - s[1]) > abs(s[4] - s[2]) * 50: pass
    # path order check: walk from U1 ball along connected segments; y of successive inner vertices non-decreasing
    u2c = U2B.get(n, (info['U2'][1], info['U2'][2]))
    centres = [(info['U1'][1], info['U1'][2]), u2c] + list(vias)
    def snap(p):
        for c in centres:
            if math.dist(p, c) <= 0.13: return (round(c[0], 3), round(c[1], 3))
        return (round(p[0], 3), round(p[1], 3))
    adj = collections.defaultdict(list)
    for s in segs:
        a, c = snap((s[1], s[2])), snap((s[3], s[4]))
        adj[a].append((c, s[0])); adj[c].append((a, s[0]))
    for v in vias:
        pass
    start = (round(info['U1'][1], 3), round(info['U1'][2], 3)); goal = (round(u2c[0], 3), round(u2c[1], 3))
    # BFS over points, vias connect layers at same point
    seen = {start}; q = [start]; par = {start: None}
    while q:
        p = q.pop(0)
        for c, l in adj[p]:
            if c not in seen: seen.add(c); par[c] = p; q.append(c)
    if goal not in seen: errs.append('not connected')
    else:
        path = []; p = goal
        while p: path.append(p); p = par[p]
        path.reverse()
        ys = [p[1] for p in path]
        # allow local decrease only inside U2 field (y>121) on the B.Cu stub
        back = max([ys[i] - ys[i + 1] for i in range(len(ys) - 1)] + [0])
        if back > 0.01: errs.append(f'backtrack {back:.2f} mm')
        lat = max(p[0] for p in path) - max(start[0], goal[0]), min(start[0], goal[0]) - min(p[0] for p in path)
        if max(lat) > (5.05 if n in CONC else 2.05): errs.append(f'lateral excursion {max(lat):.2f}')
    rows.append((n.replace('DRAM_', '') + ('*' if n in CONC else ''), len(vias), sorted(inner), round(b1, 2), round(b2, 2), errs))
    bad += bool(errs)
for r in sorted(rows): print(*r)
print('routed nets', len(rows), 'violating', bad)
print('F.Cu use (mm):', {k.replace('DRAM_', ''): round(v, 2) for k, v in fcu_mm.items()}, ' reference-rule violations', refviol)
# B.Cu-over-In4 reference report: B.Cu DDR runs between the BGA fields (gap y window) are referenced to the In4 GND
# fill; length of B.Cu (sampled every 0.1 mm) with another net's In4 track centreline within 0.3 mm.
# Report only (unavoidable crossings exist); env REFB_STRICT=<mm> turns a per-net total above <mm> into a violation.
GAP_LO, GAP_HI = float(os.environ.get('GAP_LO', '110.0')), float(os.environ.get('GAP_HI', '121.0'))
I4ALL = [(s_[1], s_[2], s_[3], s_[4], m) for m, ss in tr.items() for s_ in ss if s_[0] == 'I4']
refb = {}
for n, ss in tr.items():
    tot = 0.0
    for s_ in ss:
        if s_[0] != 'B': continue
        L = math.hypot(s_[3] - s_[1], s_[4] - s_[2]); k = max(1, int(L / 0.1))
        for j in range(k):
            x = s_[1] + (s_[3] - s_[1]) * (j + 0.5) / k; y = s_[2] + (s_[4] - s_[2]) * (j + 0.5) / k
            if not (GAP_LO < y < GAP_HI): continue
            if any(_ps(x, y, q[0], q[1], q[2], q[3]) < 0.3 for q in I4ALL if q[4] != n): tot += L / k
    if tot > 0.05: refb[n.replace('DRAM_', '')] = round(tot, 2)
_strict = float(os.environ.get('REFB_STRICT', '0') or 0)
print('B.Cu-over-In4 (mm, gap):', refb, ' strict violations', sum(1 for v in refb.values() if _strict and v > _strict))

# ---- channel capacity assertion: no orthogonal neighbour channel under U1/U2 carries more tracks than fit ----
# capacity from geometry: n tracks of the narrowest allowed width (0.076) with 0.09 gaps must fit between the two
# obstacles' keep-outs (land: 0.175+0.09; with a via hole: max(pad/2+0.09, drill/2+0.2)).
def _inter(p, q, r, s):
    def o(a, b, c): return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    return o(p, q, r) * o(p, q, s) < 0 and o(r, s, p) * o(r, s, q) < 0
VS = {}
for t in b.GetTracks():
    if t.GetClass() == 'PCB_VIA':
        VS[(round(mm(t.GetPosition().x), 2), round(mm(t.GetPosition().y), 2))] = (mm(t.GetWidth(pcbnew.F_Cu)), mm(t.GetDrillValue()))
LSEG = collections.defaultdict(list)
for t in b.GetTracks():
    if t.GetClass() == 'PCB_TRACK':
        LSEG[t.GetLayer()].append((t.GetNetname(), (mm(t.GetStart().x), mm(t.GetStart().y)), (mm(t.GetEnd().x), mm(t.GetEnd().y))))
def _ko(p, land):
    v = VS.get(p)
    k = 0.175 + 0.09 if land else 0.0
    if v: k = max(k, v[0] / 2 + 0.09, v[1] / 2 + 0.2)
    return k
def _cap(d, k1, k2):
    n = 0
    while (n + 1) * 0.076 + n * 0.09 <= d - k1 - k2 + 1e-6: n += 1
    return n
cap_viol = []; occ = collections.Counter()
for ref in ('U1', 'U2'):
    fp = b.FindFootprintByReference(ref)
    balls = {(round(mm(p.GetPosition().x), 2), round(mm(p.GetPosition().y), 2)) for p in fp.Pads()}
    bb = fp.GetBoundingBox(False, False)
    inb = lambda p: mm(bb.GetLeft()) - 1 < p[0] < mm(bb.GetRight()) + 1 and mm(bb.GetTop()) - 1 < p[1] < mm(bb.GetBottom()) + 1
    for lname, layer, pts, land in (('B.Cu', pcbnew.B_Cu, balls, True), ('In1', pcbnew.In1_Cu, {p for p in VS if inb(p)}, False),
                                    ('In4', pcbnew.In4_Cu, {p for p in VS if inb(p)}, False)):
        for (x, y) in pts:
            for dx, dy in ((0.8, 0), (0, 0.8)):
                q = (round(x + dx, 2), round(y + dy, 2))
                if q not in pts: continue
                n = len({nn for nn, a, c in LSEG[layer] if _inter((x, y), q, a, c)})
                occ[(ref, lname, n)] += 1
                cap = _cap(0.8, _ko((x, y), land), _ko(q, land))
                if n > cap: cap_viol.append((ref, lname, (x, y), q, n, cap))
print('channel occupancy (ref, layer, tracks): ' + ', '.join(f'{k}:{v}' for k, v in sorted(occ.items())))
print('channel capacity violations', len(cap_viol), cap_viol[:5])
assert not cap_viol, 'channel over capacity'
