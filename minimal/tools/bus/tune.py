"""Legal DDR length tuning: replace vertical inner-layer runs in the U1->U2 gap with 45 deg sawteeth.

Rule-compliant meander: only vertical and +-45 deg segments, monotone in y (no backtracking, no horizontal legs).
A sawtooth of amplitude a over a vertical span of 2a adds 2a(sqrt2-1) = 0.828a; a full sawtooth adds
(sqrt2-1) = 0.414 mm per mm of vertical run regardless of a. Room needed on one side: a + w/2 + SPACE.

usage: kpy_geo.sh tune.py board_in len.json board_out [--space 0.2] [--amp 0.3] [--plan out.json]
  len.json from ddr_lenrpt.py --json. Targets: per group T = max(ref_P, ref_N) of its strobe/clock pair (only the
  shorter pair member grows, so pairs stay coupled outside one short wiggle); every other net is grown towards T
  (never shortened). Delay-equivalent lengths count B.Cu/F.Cu (microstrip) at MS_FACTOR of inner-layer length.
"""
import os, sys, json, math, argparse, collections
import pcbnew
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
import shapely
from shapely.geometry import LineString, Point
from shapely.strtree import STRtree

ap = argparse.ArgumentParser()
ap.add_argument('brd'); ap.add_argument('lenj'); ap.add_argument('out')
ap.add_argument('--space', type=float, default=0.2, help='meander to other-net edge clearance (mm)')
ap.add_argument('--amp', type=float, default=0.3, help='sawtooth amplitude (mm)')
ap.add_argument('--gap', default='109.8,121.2', help='y window where meanders may go')
ap.add_argument('--plan')
ap.add_argument('--pair-space', type=float, default=None, help='spacing for the P/N skew wiggle of pair members (default = --space)')
ap.add_argument('--ms', type=float, default=0.84, help='microstrip/stripline delay ratio for B/F copper')
A = ap.parse_args()
BRD, LENJ, OUT = pg.path(A.brd), pg.path(A.lenj), pg.path(A.out)
PLAN = pg.path(A.plan) if A.plan else None
Y0, Y1 = map(float, A.gap.split(','))
MM = pcbnew.FromMM; mm = pcbnew.ToMM
K = math.sqrt(2) - 1
b = pcbnew.LoadBoard(BRD)
LJ = pg.read_json(LENJ)
S = lambda n: n.split('/')[-1].replace('DRAM_', '')
LID = {pcbnew.In1_Cu: 'I1', pcbnew.In4_Cu: 'I4', pcbnew.B_Cu: 'B', pcbnew.F_Cu: 'F'}

# obstacles per layer: (geometry, net)
obs = collections.defaultdict(list)
own = collections.defaultdict(list)          # net -> track objects
for t in b.GetTracks():
    n = S(t.GetNetname())
    if t.GetClass() == 'PCB_VIA':
        p = t.GetPosition(); g = Point(mm(p.x), mm(p.y)).buffer(max(mm(t.GetWidth(pcbnew.F_Cu)) / 2, mm(t.GetDrill()) / 2 + 0.11))
        for l in ('I1', 'I4', 'B', 'F'):
            obs[l].append((g, n))
        continue
    l = LID.get(t.GetLayer())
    if l is None: continue
    g = LineString([(mm(t.GetStart().x), mm(t.GetStart().y)), (mm(t.GetEnd().x), mm(t.GetEnd().y))]).buffer(mm(t.GetWidth()) / 2)
    obs[l].append((g, n)); own[n].append(t)
for fp in b.GetFootprints():
    for p in fp.Pads():
        bb = p.GetBoundingBox()
        g = shapely.box(mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom()))
        for L_, l in ((pcbnew.F_Cu, 'F'), (pcbnew.B_Cu, 'B'), (pcbnew.In1_Cu, 'I1'), (pcbnew.In4_Cu, 'I4')):
            if p.IsOnLayer(L_): obs[l].append((g, S(p.GetNetname())))


def tree(l):
    gs = [g for g, n in obs[l]]
    return STRtree(gs), gs, [n for g, n in obs[l]]


def ms_len(n):
    """B/F (microstrip) length of a net, to convert to delay-equivalent length"""
    return sum(mm(t.GetLength()) for t in own.get(n, []) if t.GetLayer() in (pcbnew.B_Cu, pcbnew.F_Cu))


# ---- targets
groups = LJ['groups']
pairs_of = {'LANE0': ('DQS0_P', 'DQS0_N'), 'LANE1': ('DQS1_P', 'DQS1_N'), 'A/C': ('CLK1_P', 'CLK1_N')}
need = {}
plan = {'targets': {}, 'nets': {}}
for g, G in groups.items():
    P, N = pairs_of[g]
    eff = {n: v['len'] - (1 - A.ms) * ms_len(n) for n, v in G['nets'].items()}
    T = max(eff[P], eff[N])
    plan['targets'][g] = T
    for n, v in G['nets'].items():
        need[n] = max(0.0, T - eff[n])
    # pair members: match P/N on physical length (same structure, skew spec is within the pair)
    Lp, Ln = G['nets'][P]['len'], G['nets'][N]['len']
    need[P] = max(need[P], Ln - Lp); need[N] = max(need[N], Lp - Ln)


def free_side(tr, gs, nn, l, x, y, net, side, reach):
    """distance from (x,y) to nearest other-net copper on `side` within reach, on layer l"""
    # strip on one side only, tall enough to cover a sawtooth's 45 deg legs locally
    probe = shapely.box(min(x, x + side * reach), y - 0.06, max(x, x + side * reach), y + 0.06)
    best = reach
    for i in tr.query(probe):
        if nn[i] == net: continue
        part = gs[i].intersection(probe)
        if part.is_empty: continue
        best = min(best, part.distance(Point(x, y)))
    return best


added = collections.Counter()


def vert_segs(n):
    out = []
    for t in own.get(n, []):
        l = LID.get(t.GetLayer())
        if l not in ('I1', 'I4'): continue
        x1, y1, x2, y2 = mm(t.GetStart().x), mm(t.GetStart().y), mm(t.GetEnd().x), mm(t.GetEnd().y)
        if abs(x1 - x2) > 1e-6: continue
        ya, yb = sorted((y1, y2)); ya2, yb2 = max(ya, Y0), min(yb, Y1)
        if yb2 - ya2 >= 2 * A.amp: out.append((yb2 - ya2, t, l, x1, ya, yb, ya2, yb2))
    return sorted(out, key=lambda s_: -s_[0])


def spc(n):
    return A.pair_space if (A.pair_space is not None and n in PAIRM) else A.space


def best_run(t, l, x, ya2, yb2, n):
    tr, gs, nn = tree(l); w = mm(t.GetWidth()); need_room = A.amp + w / 2 + spc(n)
    ys = [ya2 + 0.05 + 0.1 * k for k in range(int((yb2 - ya2) / 0.1))]
    best = None
    for side in (1, -1):
        cur = []
        for y in ys + [None]:
            if y is not None and free_side(tr, gs, nn, l, x, y, n, side, need_room + 0.05) >= need_room:
                cur.append(y); continue
            if cur and (best is None or cur[-1] - cur[0] > best[0]):
                best = (cur[-1] - cur[0] + 0.1, side, cur[0] - 0.05, cur[-1] + 0.05)
            cur = []
    return best, tr, gs, nn, w


PAIRM = {m for pr in pairs_of.values() for m in pr}
order = sorted([n for n in need if need[n] > 0.05], key=lambda n: (n not in PAIRM, -need[n]))   # strobes/clock first
for n in order:
    rem = need[n]; dead = set()
    while rem > 0.01:
        done = False
        for _, t, l, x, ya, yb, ya2, yb2 in vert_segs(n):
            key = (round(x, 4), round(ya, 4), round(yb, 4))
            if key in dead: continue
            best, tr, gs, nn, w = best_run(t, l, x, ya2, yb2, n)
            if not best or best[0] < 2 * A.amp: dead.add(key); continue
            span, side, s0, s1 = best
            nfull = int(min(rem / (2 * A.amp * K), span / (2 * A.amp)))
            left = rem - nfull * 2 * A.amp * K
            part = min(A.amp, left / (2 * K), (span - nfull * 2 * A.amp) / 2) if left > 0.01 else 0.0
            if part < 0.03: part = 0.0
            if nfull == 0 and part < 0.03: dead.add(key); continue
            def build(nf, pa, y0):
                pts = [(x, y0)]; y = y0
                for _k in range(nf):
                    pts += [(x + side * A.amp, y + A.amp), (x, y + 2 * A.amp)]; y += 2 * A.amp
                if pa:
                    pts += [(x + side * pa, y + pa), (x, y + 2 * pa)]; y += 2 * pa
                return pts
            def clear(pts):
                g = LineString(pts).buffer(w / 2).buffer(spc(n))
                return not any(nn[i] != n and gs[i].intersects(g) for i in tr.query(g))
            found = None
            for nf in range(nfull, -1, -1):
                pa = part if nf == nfull else min(A.amp, max(0.0, rem - nf * 2 * A.amp * K) / (2 * K))
                if pa < 0.03: pa = 0.0
                if nf == 0 and pa < 0.03: break
                ln = nf * 2 * A.amp + 2 * pa
                for k in range(int(max(0.0, span - ln) / 0.1) + 1):
                    pts = build(nf, pa, s0 + 0.1 * k)
                    if clear(pts): found = (pts, (nf * 2 * A.amp + 2 * pa) * K); break
                if found: break
            if not found: dead.add(key); continue
            pts, gain = found
            net = t.GetNet(); lay = t.GetLayer(); W_ = t.GetWidth()
            b.Remove(t); own[n].remove(t)
            allp = [(x, ya)] + pts + [(x, yb)]
            clean = [allp[0]]
            for p_ in allp[1:]:
                if math.dist(p_, clean[-1]) > 1e-6: clean.append(p_)
            for p_, q_ in zip(clean, clean[1:]):
                nt = pcbnew.PCB_TRACK(b); nt.SetStart(pcbnew.VECTOR2I(MM(p_[0]), MM(p_[1]))); nt.SetEnd(pcbnew.VECTOR2I(MM(q_[0]), MM(q_[1])))
                nt.SetWidth(W_); nt.SetLayer(lay); nt.SetNet(net); b.Add(nt); own[n].append(nt)
                obs[l].append((LineString([p_, q_]).buffer(w / 2), n))
            rem -= gain; added[n] += gain; done = True
            break
        if not done: break
    plan['nets'][n] = dict(need=round(need[n], 3), added=round(added[n], 3), short=round(max(0, rem), 3))

b.Save(OUT)
if PLAN: pg.write_json(PLAN, plan, indent=1)
print('targets', {g: round(T, 3) for g, T in plan['targets'].items()})
print('nets tuned', sum(1 for v in plan['nets'].values() if v['added'] > 0), 'total added %.2f mm' % sum(added.values()))
for n, v in sorted(plan['nets'].items(), key=lambda kv: -kv[1]['short']):
    if v['short'] > 0.01: print(f"  short {n:8s} need {v['need']:5.2f} added {v['added']:5.2f} short {v['short']:5.2f}")
