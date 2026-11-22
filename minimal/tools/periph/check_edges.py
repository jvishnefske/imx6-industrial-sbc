"""Hard check: every edge-mounted connector mates outward through the nearest board edge, front face flush.
For each connector footprint in TABLE: the local mating vector is rotated by the footprint orientation and
must point out through the nearest Edge.Cuts side (of the bounding box); the front face must sit within
TOL of that edge (negative = recessed, positive = overhang).
usage: kpy.sh check_edges.py board.kicad_pcb [before.kicad_pcb]   (exit 1 on failure; with a second board a
       before/after table is printed, only the first board is judged)"""
import sys, math
import pcbnew

mm = pcbnew.ToMM
TOL = (-0.6, 0.3)
# footprint name -> (local mating unit vector, front-face offset along it: number, or 'fab'/'crt' = outline extreme)
TABLE = {
    'USB_C_Receptacle_HRO_TYPE-C-31-M-12': ((0, 1), 'fab'),       # pads at -y, receptacle mouth at +y fab line
    'RJ45_BOOMELE_RJ45-B-1x1': ((0, -1), 'fab'),                    # plug opening at the -y fab line (y=-8)
    'HR911130A': ((0, -1), 'fab'),                                  # HanRun MagJack: plug opening at -y fab line (y=-10.92)
    'JST_SH_SM04B-SRSS-TB_1x04-1MP_P1.00mm_Horizontal': ((0, 1), 2.575),   # contacts at rear (-y), mouth +y
    'TerminalBlock_Phoenix_PT-1,5-3-3.5-H_1x03_P3.50mm_Horizontal': ((0, 1), 4.5),  # wire entries at +y lip
    'microSD_HC_Molex_104031-0811': ((0, -1), 'crt'),               # card slot -y (fab card outline overhangs)
    'Hirose_FH12-36S-0.5SH_1x36-1MP_P0.50mm_Horizontal': ((0, 1), 3.4),  # (old J11 motor FPC)
    'Molex_Pico-Lock_504050-0691_1x06-1MP_P1.50mm_Horizontal': ((0, 1), 'fab'),  # J11 motor outputs: plug enters at +y
}

def outline_extreme(f, layer, u):
    g = pcbnew.FOOTPRINT(f); g.SetOrientationDegrees(0); g.SetPosition(pcbnew.VECTOR2I(0, 0))
    if g.IsFlipped(): g.Flip(g.GetPosition(), pcbnew.FLIP_DIRECTION_TOP_BOTTOM)
    best = None
    for it in g.GraphicalItems():
        if it.GetLayer() != layer or not isinstance(it, pcbnew.PCB_SHAPE): continue
        try: pts = [it.GetStart(), it.GetEnd()] if it.GetShape() in (pcbnew.SHAPE_T_SEGMENT, pcbnew.SHAPE_T_RECT) else None
        except Exception: pts = None
        if pts is None:
            q = it.GetBoundingBox(); hw = it.GetWidth() / 2
            pts = [pcbnew.VECTOR2I(int(q.GetLeft() + hw), int(q.GetTop() + hw)), pcbnew.VECTOR2I(int(q.GetRight() - hw), int(q.GetBottom() - hw))]
        for p in pts:
            d = mm(p.x) * u[0] + mm(p.y) * u[1]
            best = d if best is None else max(best, d)
    return best

def rot(u, deg):                       # KiCad orientation: CCW on screen, y down
    t = math.radians(deg); c, s = math.cos(t), math.sin(t)
    return (u[0] * c + u[1] * s, -u[0] * s + u[1] * c)

def survey(path):
    b = pcbnew.LoadBoard(path)
    E = b.GetBoardEdgesBoundingBox(); X0, Y0, X1, Y1 = mm(E.GetLeft()), mm(E.GetTop()), mm(E.GetRight()), mm(E.GetBottom())
    rows = {}
    for f in b.GetFootprints():
        name = str(f.GetFPID().GetLibItemName())
        if name not in TABLE: continue
        u, off = TABLE[name]
        if off in ('fab', 'crt'): off = outline_extreme(f, pcbnew.F_Fab if off == 'fab' else pcbnew.F_CrtYd, u)
        p = f.GetPosition(); px, py = mm(p.x), mm(p.y)
        d = rot(u, f.GetOrientationDegrees())
        if f.IsFlipped(): d = (d[0], -d[1])
        fx, fy = px + off * d[0], py + off * d[1]          # front-face centre
        dist = {'W': fx - X0, 'E': X1 - fx, 'N': fy - Y0, 'S': Y1 - fy}
        side = min(dist, key=dist.get)
        out = {'W': (-1, 0), 'E': (1, 0), 'N': (0, -1), 'S': (0, 1)}[side]
        dot = d[0] * out[0] + d[1] * out[1]
        over = -dist[side]                                  # >0 overhang, <0 recessed
        facing = {(-1, 0): 'W', (1, 0): 'E', (0, -1): 'N', (0, 1): 'S'}.get((round(d[0]), round(d[1])), '%.2f,%.2f' % d)
        ok = dot > 0.999 and TOL[0] <= over <= TOL[1]
        rows[f.GetReference()] = dict(fp='_'.join(name.split('_')[:2]), pos=(px, py), rot=f.GetOrientationDegrees(),
                                      faces=facing, edge=side, over=over, ok=ok)
    return rows

now = survey(sys.argv[1])
was = survey(sys.argv[2]) if len(sys.argv) > 2 else None
fmt = '%-4s %-16s %-24s %-5s %-4s %8s  %s'
if was:
    print('%-4s %-16s | %-38s | %-38s' % ('ref', 'fp', 'before: pos rot faces/edge front', 'after: pos rot faces/edge front'))
    for r in sorted(set(now) | set(was)):
        def cell(x):
            if not x: return '-'
            return '(%6.2f,%6.2f) %4d %s/%s %+5.2f %s' % (x['pos'] + (x['rot'], x['faces'], x['edge'], x['over'], 'ok' if x['ok'] else 'BAD'))
        print('%-4s %-16s | %-38s | %-38s' % (r, (now.get(r) or was[r])['fp'], cell(was.get(r)), cell(now.get(r))))
else:
    print(fmt % ('ref', 'fp', 'pos', 'rot', 'face', 'front', 'result'))
    for r, x in sorted(now.items()):
        print(fmt % (r, x['fp'], '(%.2f, %.2f)' % x['pos'], '%d' % x['rot'], '%s/%s' % (x['faces'], x['edge']), '%+.2f' % x['over'], 'PASS' if x['ok'] else 'FAIL'))
bad = [r for r, x in now.items() if not x['ok']]
if not now: print('FAIL: no edge connectors found'); sys.exit(1)
if bad:
    print('FAIL edge connectors (mating dir must equal nearest edge, front within %+.1f..%+.1f mm): %s' % (TOL + (', '.join(sorted(bad)),))); sys.exit(1)
print('PASS %d edge connectors face outward, front flush within %+.1f..%+.1f mm' % ((len(now),) + TOL))
