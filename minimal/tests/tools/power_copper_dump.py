"""Dump the copper of selected nets of a zone-FILLED .kicad_pcb to JSON (run with KiCad's own python + pcbnew).

  power_copper_dump.py BOARD.kicad_pcb NETS.json OUT.json

The board must already carry kicad-cli's zone fills (`kicad-cli pcb drc --refill-zones --save-board` on a copy): the
python ZONE_FILLER does not apply the project rules and fills differently, so zones are NOT refilled here.

NETS.json: ["net name", ...]
Output (mm):
  layers: [copper layer names, top to bottom]
  nets: {net: {
     copper: {layer: [[outline [[x, y], ...], hole, hole, ...], ...]}   union of tracks, arcs, pads, via pads and filled
                                                                        zone polygons of the net on that layer
     pads:   [{ref, num, value, layers, x, y, drill (0 = SMD), courtyard (pad centre inside its footprint's courtyard),
               poly: {layer: [[outline, holes...], ...]}}]
     vias:   [{x, y, drill, layers (span), pad: {layer: diameter} (layers where the via has an annular ring)}]}}
"""
import json
import sys

import pcbnew

MM = 1e-6
ERR = 5000  # 5 um arc approximation


def poly_out(ps):
    ps.Simplify()
    out = []
    for i in range(ps.OutlineCount()):
        rings = [ps.Outline(i)] + [ps.Hole(i, h) for h in range(ps.HoleCount(i))]
        out.append([[[ring.CPoint(k).x * MM, ring.CPoint(k).y * MM] for k in range(ring.PointCount())]
                    for ring in rings])
    return out


def item_poly(item, layer):
    ps = pcbnew.SHAPE_POLY_SET()
    item.TransformShapeToPolygon(ps, layer, 0, ERR, pcbnew.ERROR_INSIDE)
    return ps


def main(src, nets_json, out):
    b = pcbnew.LoadBoard(src)
    with open(nets_json) as f:
        want = set(json.load(f))
    cu = list(b.GetEnabledLayers().CuStack())
    names = {l: b.GetLayerName(l) for l in cu}
    acc = {n: {l: pcbnew.SHAPE_POLY_SET() for l in cu} for n in want}
    res = {n: dict(copper={}, pads=[], vias=[]) for n in want}
    for t in b.GetTracks():
        n = t.GetNetname()
        if n not in want:
            continue
        if t.GetClass() == 'PCB_VIA':
            pos = t.GetPosition()
            v = dict(x=pos.x * MM, y=pos.y * MM, drill=t.GetDrill() * MM,
                     layers=[names[l] for l in cu if t.IsOnLayer(l)], pad={})
            for l in cu:
                if t.IsOnLayer(l) and t.FlashLayer(l):
                    v['pad'][names[l]] = t.GetWidth(l) * MM
                    acc[n][l].BooleanAdd(item_poly(t, l))
            res[n]['vias'].append(v)
        else:
            l = t.GetLayer()
            if l in acc[n]:
                acc[n][l].BooleanAdd(item_poly(t, l))
    for fp in b.GetFootprints():
        side = pcbnew.F_CrtYd if not fp.IsFlipped() else pcbnew.B_CrtYd
        cy = fp.GetCourtyard(side)
        for p in fp.Pads():
            n = p.GetNetname()
            if n not in want:
                continue
            pos = p.GetPosition()
            inside = bool(cy.OutlineCount()) and cy.Contains(pcbnew.VECTOR2I(pos.x, pos.y))
            d = dict(ref=fp.GetReference(), num=p.GetNumber(), value=fp.GetValue(), x=pos.x * MM, y=pos.y * MM,
                     drill=(min(p.GetDrillSize().x, p.GetDrillSize().y) * MM
                            if p.GetAttribute() == pcbnew.PAD_ATTRIB_PTH else 0.0),
                     courtyard=inside, layers=[], poly={})
            for l in cu:
                if p.IsOnLayer(l) and p.FlashLayer(l):
                    ps = item_poly(p, l)
                    d['layers'].append(names[l])
                    acc[n][l].BooleanAdd(ps)
                    d['poly'][names[l]] = poly_out(pcbnew.SHAPE_POLY_SET(ps))
            res[n]['pads'].append(d)
    for z in b.Zones():
        n = z.GetNetname()
        if n not in want or z.GetIsRuleArea():
            continue
        for l in cu:
            if z.IsOnLayer(l) and z.HasFilledPolysForLayer(l):
                acc[n][l].BooleanAdd(pcbnew.SHAPE_POLY_SET(z.GetFilledPolysList(l)))
    for n in want:
        for l in cu:
            if acc[n][l].OutlineCount():
                res[n]['copper'][names[l]] = poly_out(acc[n][l])
    with open(out, 'w') as f:
        json.dump(dict(layers=[names[l] for l in cu], nets=res), f)


if __name__ == '__main__':
    main(*sys.argv[1:4])
