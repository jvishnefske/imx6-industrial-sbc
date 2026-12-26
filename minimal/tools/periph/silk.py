"""Move silkscreen texts of the given footprints off pads (exposed copper), off other silk and inside the board:
nearest free spot on rings around the original position. Footprint graphics are left alone.

usage: kpy silk.py BOARD.kicad_pcb REF[,REF...]         (edits in place)
"""
import math
import sys

import pcbnew
import shapely
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

MM, mm = pcbnew.FromMM, pcbnew.ToMM
pcb, refs = pg.path(sys.argv[1]), sys.argv[2].split(',')
b = pcbnew.LoadBoard(pcb)
clr = mm(b.GetDesignSettings().m_SilkClearance) + 0.05
E = b.GetBoardEdgesBoundingBox()
inner = shapely.box(mm(E.GetLeft()), mm(E.GetTop()), mm(E.GetRight()), mm(E.GetBottom())).buffer(-0.35)


def box(bb):
    return shapely.box(mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom()))


def texts(f, layer):
    out = [t for t in [f.Reference(), f.Value()] + [g for g in f.GraphicalItems() if isinstance(g, pcbnew.PCB_TEXT)]
           if t.IsVisible() and t.GetLayer() == layer]
    return out


moved = 0
for ref in refs:
    f = b.FindFootprintByReference(ref)
    if f is None:
        continue
    layer = pcbnew.B_SilkS if f.IsFlipped() else pcbnew.F_SilkS
    culayer = pcbnew.B_Cu if f.IsFlipped() else pcbnew.F_Cu
    for t in texts(f, layer):
        pads = [box(q.GetBoundingBox()) for g in b.GetFootprints() for q in g.Pads() if q.IsOnLayer(culayer)]
        silk = []
        for g in b.GetFootprints():
            for it in list(g.GraphicalItems()) + [g.Reference(), g.Value()]:
                if it.GetLayer() == layer and (not hasattr(it, 'IsVisible') or it.IsVisible()) and it.m_Uuid.AsString() != t.m_Uuid.AsString():
                    silk.append(box(it.GetBoundingBox()))
        obst = shapely.STRtree(pads + silk)
        x0, y0 = mm(t.GetPosition().x), mm(t.GetPosition().y)

        def free():
            g = box(t.GetBoundingBox())
            return inner.contains(g) and not len(obst.query(g.buffer(clr), predicate='intersects'))
        if free():
            continue
        done = False
        for r in [0.25 * i for i in range(1, 50)]:
            for k in range(16):
                a = 2 * math.pi * k / 16
                t.SetPosition(pcbnew.VECTOR2I(MM(x0 + r * math.cos(a)), MM(y0 + r * math.sin(a))))
                if free():
                    done = True; break
            if done:
                break
        if not done:
            t.SetPosition(pcbnew.VECTOR2I(MM(x0), MM(y0)))
            if t is f.Reference():
                t.SetVisible(False)       # last resort: hide the reference (stays on the fab layer)
            print(ref, repr(t.GetText()), 'no free spot', '(hidden)' if t is f.Reference() else '')
        else:
            moved += 1
pg.save_board(pcbnew, pcb, b)
print('silk texts moved', moved)
