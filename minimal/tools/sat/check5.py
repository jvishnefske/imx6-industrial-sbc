"""v5 checker: also rejects horizontal segments, any angle other than 90/45 deg, and any backtracking in y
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
rows = []; bad = 0
for n, info in NETS.items():
    if n not in tr: continue
    segs = tr[n]; vias = vi[n]
    errs = []
    if len(vias) > 2: errs.append(f'{len(vias)} vias')
    lays = {s[0] for s in segs}
    if 'F' in lays: errs.append('F.Cu used')
    inner = lays & {'I1', 'I4'}
    if len(inner) != 1: errs.append(f'inner layers {sorted(inner)}')
    # B.Cu length per end (U1 end: y<116, U2 end: y>116)
    b1 = sum(math.dist(s[1:3], s[3:5]) for s in segs if s[0] == 'B' and max(s[2], s[4]) < 116)
    b2 = sum(math.dist(s[1:3], s[3:5]) for s in segs if s[0] == 'B' and min(s[2], s[4]) > 116)
    if b1 > 3.0 + 1e-6 or b2 > 3.0 + 1e-6: errs.append(f'B.Cu escape {b1:.2f}/{b2:.2f}')
    # direction rule: every segment vertical or 45 deg, never horizontal
    for s_ in segs:
        dx, dy = abs(s_[3] - s_[1]), abs(s_[4] - s_[2])
        if dy < 1e-4: errs.append(f'horizontal seg on {s_[0]} at y={s_[2]:.2f}'); break
        if dx > 1e-4 and abs(dx - dy) > 2e-3: errs.append(f'non-45 seg on {s_[0]} ({dx:.3f},{dy:.3f})'); break
    for s in segs:
        if s[0] in ('I1', 'I4') and abs(s[4] - s[2]) > 1e-6 and abs(s[3] - s[1]) > abs(s[4] - s[2]) * 50: pass
    # path order check: walk from U1 ball along connected segments; y of successive inner vertices non-decreasing
    adj = collections.defaultdict(list)
    for s in segs:
        a, c = (round(s[1], 3), round(s[2], 3)), (round(s[3], 3), round(s[4], 3))
        adj[a].append((c, s[0])); adj[c].append((a, s[0]))
    for v in vias:
        pass
    start = (round(info['U1'][1], 3), round(info['U1'][2], 3)); goal = (round(info['U2'][1], 3), round(info['U2'][2], 3))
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
        if max(lat) > 2.05: errs.append(f'lateral excursion {max(lat):.2f}')
    rows.append((n.replace('DRAM_', ''), len(vias), sorted(inner), round(b1, 2), round(b2, 2), errs))
    bad += bool(errs)
for r in sorted(rows): print(*r)
print('routed nets', len(rows), 'violating', bad)
