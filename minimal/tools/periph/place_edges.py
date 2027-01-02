"""Edge-connector alignment pass (2026-11-20).
J10 (Phoenix PT-1,5-H, wire entry local +y, lip y=+4.5) -> rot 0, lip flush with the south edge.
J9  (JST SH horizontal, opening local +y, front y=+2.575) -> rot 270, front flush with the west edge.
Candidate positions are scored by exact courtyard/track collisions; the winner is the candidate with the
fewest neighbours to move (ties: closest to the preferred spot). Blocking small untracked 2-pad parts are
re-homed with a spiral search; tracked parts, U1/U2 and anything with copper routed to it never move.
usage: kpy_geo.sh place_edges.py in.kicad_pcb out.kicad_pcb [--dry]"""
import sys, math
import pcbnew
import numpy as np

IN, OUT = sys.argv[1], sys.argv[2]
DRY = '--dry' in sys.argv
MM = pcbnew.FromMM; mm = pcbnew.ToMM
b = pcbnew.LoadBoard(IN)
fps = {f.GetReference(): f for f in b.GetFootprints()}
E = b.GetBoardEdgesBoundingBox(); EX0, EY0, EX1, EY1 = mm(E.GetLeft()), mm(E.GetTop()), mm(E.GetRight()), mm(E.GetBottom())

def cyard(f):
    try:
        bb = f.GetCourtyard(pcbnew.B_CrtYd if f.IsFlipped() else pcbnew.F_CrtYd).BBox()
        if bb.GetWidth() > 0: return (mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom()))
    except Exception:
        pass  # no usable courtyard on this footprint: fall back to its bounding box below
    bb = f.GetBoundingBox(False, False)
    return (mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom()))
def hit(a, c, g=0.05): return a[0] < c[2] + g and c[0] < a[2] + g and a[1] < c[3] + g and c[1] < a[3] + g
def is_tht(f): return any(p.GetAttribute() in (pcbnew.PAD_ATTRIB_PTH, pcbnew.PAD_ATTRIB_NPTH) for p in f.Pads())

ends, TRK_F, TRK_ALL = {}, [], []
for tr in b.GetTracks():
    if tr.GetClass() == 'PCB_VIA':
        p = tr.GetPosition(); r = mm(tr.GetWidth(pcbnew.F_Cu)) / 2
        bx = (mm(p.x) - r, mm(p.y) - r, mm(p.x) + r, mm(p.y) + r); TRK_F.append(bx); TRK_ALL.append(bx)
        ends.setdefault(tr.GetNetCode(), []).append(p)
    else:
        s, e = tr.GetStart(), tr.GetEnd(); w = mm(tr.GetWidth()) / 2
        bx = (min(mm(s.x), mm(e.x)) - w, min(mm(s.y), mm(e.y)) - w, max(mm(s.x), mm(e.x)) + w, max(mm(s.y), mm(e.y)) + w)
        TRK_ALL.append(bx)
        if tr.GetLayer() == pcbnew.F_Cu: TRK_F.append(bx)
        ends.setdefault(tr.GetNetCode(), []).extend([s, e])
TRACKED = {r for r, f in fps.items() if any(any(p.HitTest(q) for q in ends.get(p.GetNetCode(), ())) for p in f.Pads() if p.GetNetCode() > 0)}
for r in ('J9', 'J10'): assert r not in TRACKED, r + ' has copper routed to it'
TRKF, TRKA = np.array(TRK_F), np.array(TRK_ALL)
CY = {r: cyard(f) for r, f in fps.items()}
THT = {r: is_tht(f) for r, f in fps.items()}
MOVABLE = lambda r: r not in TRACKED and r not in ('U1', 'U2') and len(list(fps[r].Pads())) <= 3 and not r.startswith(('MH', 'FID', 'J', 'U', 'SW'))

def rel_cy(ref, rot):
    f = fps[ref]; p0, r0 = f.GetPosition(), f.GetOrientationDegrees()
    f.SetOrientationDegrees(rot); f.SetPosition(pcbnew.VECTOR2I(0, 0)); c = cyard(f)
    f.SetOrientationDegrees(r0); f.SetPosition(p0); return c

def blockers(ref, c, skip=()):
    parts = [r for r in fps if r != ref and r not in skip and hit(c, CY[r]) and not (fps[r].IsFlipped() and not THT[ref])]
    T = TRKA if THT[ref] else TRKF
    ntr = int(np.sum((T[:, 0] < c[2]) & (c[0] < T[:, 2]) & (T[:, 1] < c[3]) & (c[1] < T[:, 3])))
    return parts, ntr

def evaluate(ref, x, y, rot, edge_side):
    c0 = rel_cy(ref, rot); c = (c0[0] + x, c0[1] + y, c0[2] + x, c0[3] + y)
    lim = [EX0 + 0.3, EY0 + 0.3, EX1 - 0.3, EY1 - 0.3]
    lim[{'W': 0, 'N': 1, 'E': 2, 'S': 3}[edge_side]] += {'W': -1.5, 'N': -1.5, 'E': 1.5, 'S': 1.5}[edge_side]
    inside = c[0] >= lim[0] and c[1] >= lim[1] and c[2] <= lim[2] and c[3] <= lim[3]
    parts, ntr = blockers(ref, c)
    ok = inside and ntr == 0 and all(MOVABLE(r) for r in parts)
    return dict(ref=ref, x=round(x, 2), y=round(y, 2), rot=rot, cy=[round(v, 2) for v in c], parts=parts, tracks=ntr, inside=inside, ok=ok)

def set_pose(ref, x, y, rot):
    f = fps[ref]; f.SetOrientationDegrees(rot); f.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y))); CY[ref] = cyard(f)

def spiral(ref, tx, ty, fixed, rmax=10, step=0.25):
    f = fps[ref]; rots = (f.GetOrientationDegrees(), (f.GetOrientationDegrees() + 90) % 360)
    rel = {r: rel_cy(ref, r) for r in rots}
    for rr in [i * step for i in range(int(rmax / step) + 1)]:
        n = max(4, int(8 * rr / step))
        cand = [(tx, ty)] if rr == 0 else [(tx + rr * math.cos(2 * math.pi * q / n), ty + rr * math.sin(2 * math.pi * q / n)) for q in range(n)]
        for x, y in cand:
            x, y = round(x / 0.05) * 0.05, round(y / 0.05) * 0.05
            for rot in rots:
                c0 = rel[rot]; c = (c0[0] + x, c0[1] + y, c0[2] + x, c0[3] + y)
                if c[0] < EX0 + 0.3 or c[1] < EY0 + 0.3 or c[2] > EX1 - 0.3 or c[3] > EY1 - 0.3: continue
                parts, ntr = blockers(ref, c)
                if not parts and not ntr:
                    set_pose(ref, x, y, rot); return (round(x, 2), round(y, 2), rot)
    raise RuntimeError('no spot for ' + ref)

def margin(c):
    """smallest courtyard gap to any other front part (along-edge neighbours decide the tie)"""
    a = c['cy']; best = 99.0
    for r, o in CY.items():
        if r == c['ref'] or r in c['parts'] or fps[r].IsFlipped(): continue
        dx = max(o[0] - a[2], a[0] - o[2], 0); dy = max(o[1] - a[3], a[1] - o[3], 0)
        best = min(best, math.hypot(dx, dy))
    return best

COPPER_EDGE = 0.3 + 0.05                  # rex.kicad_pro min_copper_edge_clearance + margin
def pad_reach(ref, rot, side):
    """how far the pad copper reaches past the footprint origin toward edge `side` at rotation rot"""
    f = fps[ref]; p0, r0 = f.GetPosition(), f.GetOrientationDegrees()
    f.SetOrientationDegrees(rot); f.SetPosition(pcbnew.VECTOR2I(0, 0))
    bbs = [p.GetBoundingBox() for p in f.Pads()]
    v = {'W': -min(mm(q.GetLeft()) for q in bbs), 'E': max(mm(q.GetRight()) for q in bbs),
         'N': -min(mm(q.GetTop()) for q in bbs), 'S': max(mm(q.GetBottom()) for q in bbs)}[side]
    f.SetOrientationDegrees(r0); f.SetPosition(p0); return v
def standoff(ref, rot, side, front):
    """origin distance from the edge: front face flush unless pad copper would violate edge clearance"""
    return max(front, pad_reach(ref, rot, side) + COPPER_EDGE)

# ---------------------------------------------------------------- candidates
LIP_J10 = standoff('J10', 0, 'S', 4.5)
FRONT_J9 = standoff('J9', 270, 'W', 2.575)   # MP pads overhang the mouth -> recessed ~0.55 mm
print('standoff J10 %.3f (front 4.5)  J9 %.3f (front 2.575)' % (LIP_J10, FRONT_J9))
cands = {
    'J10': [evaluate('J10', x, EY1 - LIP_J10, 0, 'S') for x in
            [113.0, 114.0, 114.5, 115.0, 115.5, 115.75, 116.0, 116.25, 116.5, 117.0, 117.5, 118.0, 120.0, 122.7]],
    'J9': [evaluate('J9', EX0 + FRONT_J9, y, 270, 'W') for y in
           [78.75, 79.0, 79.25, 79.5, 79.75, 80.0, 80.25, 80.5]],
}
pick = {}
for ref, cl in cands.items():
    print('==', ref)
    for c in cl: print('  margin %.2f x %.2f y %.2f rot %d cy %s parts %s tracks %d inside %s ok %s' % (margin(c), c['x'], c['y'], c['rot'], c['cy'], c['parts'], c['tracks'], c['inside'], c['ok']))
    good = [c for c in cl if c['ok']]
    if not good: raise SystemExit('no candidate for ' + ref)
    pick[ref] = min(good, key=lambda c: (len(c['parts']), -margin(c)))
    print('  -> pick', pick[ref]['x'], pick[ref]['y'], pick[ref]['rot'], 'moves', pick[ref]['parts'])
if DRY: sys.exit(0)
moved = {}
for ref, c in pick.items():
    set_pose(ref, c['x'], c['y'], c['rot'])
for ref, c in pick.items():
    for r in c['parts']:
        o = fps[r].GetPosition(); old = (round(mm(o.x), 2), round(mm(o.y), 2))
        moved[r] = (old, spiral(r, mm(o.x), mm(o.y), set(pick)))
print('nudged', moved)
for ref in pick: assert not blockers(ref, CY[ref])[0] and not blockers(ref, CY[ref])[1], ref
b.Save(OUT)
