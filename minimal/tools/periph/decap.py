"""Put decoupling capacitors next to the supply pin they serve: nearest spot on rings around the pin where the cap's
courtyard overlaps no other same-side courtyard and stays inside the board (copper-to-edge), trying 0/90/180/270.

usage: kpy decap.py BOARD.kicad_pcb CAP=IC.PIN [CAP=IC.PIN ...]        (edits in place, in the order given)
"""
import math
import sys

import pcbnew
import shapely
from shapely.affinity import translate
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

MM, mm = pcbnew.FromMM, pcbnew.ToMM
pcb, pairs = pg.path(sys.argv[1]), [a.split('=') for a in sys.argv[2:]]
b = pcbnew.LoadBoard(pcb)
edge_clr = mm(b.GetDesignSettings().m_CopperEdgeClearance)
ps = pcbnew.SHAPE_POLY_SET(); b.GetBoardPolygonOutlines(ps, True)
board = shapely.Polygon([(mm(ps.Outline(0).CPoint(i).x), mm(ps.Outline(0).CPoint(i).y)) for i in range(ps.Outline(0).PointCount())])
inner = board.buffer(-edge_clr)


def court(f):
    cy = f.GetCourtyard(pcbnew.B_CrtYd if f.IsFlipped() else pcbnew.F_CrtYd)
    if not cy.OutlineCount():
        return None
    o = cy.Outline(0)
    return shapely.Polygon([(mm(o.CPoint(i).x), mm(o.CPoint(i).y)) for i in range(o.PointCount())])


def copper(f):
    gs = []
    for p in f.Pads():
        bb = p.GetBoundingBox()
        gs.append(shapely.box(mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom())))
    return shapely.union_all(gs)


for cap, target in pairs:
    ic, pin = target.split('.')
    f = b.FindFootprintByReference(cap)
    u = b.FindFootprintByReference(ic)
    pp = next(p for p in u.Pads() if p.GetNumber() == pin)
    px, py = mm(pp.GetPosition().x), mm(pp.GetPosition().y)
    # copper of other nets on the cap's side (pads, tracks, vias) + clearance: decaps must not land on routing
    side_layer = pcbnew.B_Cu if f.IsFlipped() else pcbnew.F_Cu
    cu = []
    for g in b.GetFootprints():
        if g.GetReference() == cap:
            continue
        for q in g.Pads():
            if q.IsOnLayer(side_layer):
                bb = q.GetBoundingBox(); cu.append((shapely.box(mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom())), q.GetNetname()))
    for t in b.GetTracks():
        if t.GetClass() == 'PCB_VIA':
            cu.append((shapely.Point(mm(t.GetPosition().x), mm(t.GetPosition().y)).buffer(mm(t.GetWidth(side_layer)) / 2), t.GetNetname()))
        elif t.GetLayer() == side_layer:
            cu.append((shapely.LineString([(mm(t.GetStart().x), mm(t.GetStart().y)), (mm(t.GetEnd().x), mm(t.GetEnd().y))]).buffer(mm(t.GetWidth()) / 2), t.GetNetname()))
    cutree = shapely.STRtree([g for g, n in cu])
    others = [(court(g), g.IsFlipped()) for g in b.GetFootprints() if g.GetReference() != cap]
    others = [g for g, fl in others if g is not None and fl == f.IsFlipped()]
    tree = shapely.STRtree(others)
    best = None
    for r in [0.8 + 0.25 * i for i in range(40)]:
        for k in range(24):
            a = 2 * math.pi * k / 24
            x, y = px + r * math.cos(a), py + r * math.sin(a)
            for rot in (0, 90, 180, 270):
                f.SetOrientationDegrees(rot)
                f.SetPosition(pcbnew.VECTOR2I(MM(round(x, 3)), MM(round(y, 3))))
                c = court(f)
                if c is None or not inner.contains(copper(f)):
                    continue
                hit = [i for i in tree.query(c, predicate='intersects') if others[i].intersection(c).area > 1e-12]
                if hit:
                    continue
                clash = False
                for q in f.Pads():
                    bb = q.GetBoundingBox()
                    qg = shapely.box(mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom())).buffer(0.25)
                    if any(cu[i][1] != q.GetNetname() for i in cutree.query(qg, predicate='intersects')):
                        clash = True; break
                if clash:
                    continue
                # prefer the orientation whose same-net pad is closest to the pin
                d = min(math.hypot(mm(q.GetPosition().x) - px, mm(q.GetPosition().y) - py)
                        for q in f.Pads() if q.GetNetname() == pp.GetNetname())
                if best is None or d < best[0] - 1e-6:
                    best = (d, x, y, rot)
        if best is not None:
            break
    if best is None:
        print(cap, 'no spot found near', target); continue
    d, x, y, rot = best
    f.SetOrientationDegrees(rot); f.SetPosition(pcbnew.VECTOR2I(MM(round(x, 3)), MM(round(y, 3))))
    print(f'{cap} -> {target}: ({x:.2f}, {y:.2f}) rot {rot}, pad {d:.2f} mm from the pin')
pg.save_board(pcbnew, pcb, b)
