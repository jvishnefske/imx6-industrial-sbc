"""Add F.Cu copper pours for a power net along its existing tracks (union of the tracks buffered by MARGIN mm),
so the fill carries more current than the tracks alone; KiCad fills around other nets with their clearances.

usage: kpy net_pour.py BOARD.kicad_pcb NET_SUFFIX [MARGIN=0.8]     (adds zones named kopt-pour-<net>; edits in place)
"""
import sys
import pcbnew
import shapely
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

pcb, suffix = pg.path(sys.argv[1]), sys.argv[2]
margin = float(sys.argv[3]) if len(sys.argv) > 3 else 0.8
MM, mm = pcbnew.FromMM, pcbnew.ToMM
b = pcbnew.LoadBoard(pcb)
segs = [t for t in b.GetTracks() if t.GetClass() == 'PCB_TRACK' and t.GetLayer() == pcbnew.F_Cu and t.GetNetname().endswith(suffix)]
net = segs[0].GetNet()
g = shapely.union_all([shapely.LineString([(mm(t.GetStart().x), mm(t.GetStart().y)), (mm(t.GetEnd().x), mm(t.GetEnd().y))])
                       .buffer(mm(t.GetWidth()) / 2 + margin, join_style='mitre', cap_style='square') for t in segs]).simplify(0.05)
polys = list(g.geoms) if g.geom_type == 'MultiPolygon' else [g]
for i, poly in enumerate(polys):
    z = pcbnew.ZONE(b)
    z.SetLayer(pcbnew.F_Cu); z.SetNet(net); z.SetZoneName(f'kopt-pour-{suffix.strip("/")}-{i}')
    z.SetAssignedPriority(5); z.SetMinThickness(MM(0.2))
    z.SetPadConnection(pcbnew.ZONE_CONNECTION_FULL)
    o = z.Outline(); o.NewOutline()
    for x, y in list(poly.exterior.coords)[:-1]:
        o.Append(MM(x), MM(y))
    b.Add(z)
pcbnew.ZONE_FILLER(b).Fill(b.Zones())
pg.save_board(pcbnew, pcb, b)
print('pours added', len(polys), 'area mm2', round(g.area, 1))
