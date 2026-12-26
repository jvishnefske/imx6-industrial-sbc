"""Write a topological solution as a route-plan sketch onto a COPY of the board.
User.1 "Route plan" = all nets; User.2/3/4 = B.Cu / In1 / In4 parts of the plan.
Labels at shared gaps give the solved left-to-right order; circles mark chosen via sites / VIPs.
DDR signal tracks and signal vias are stripped from the copy so the plan is the only DDR routing shown.
usage: kpy.sh export_sketch.py snapshot.kicad_pcb model.json solution.json plan.kicad_pcb"""
import sys, os
import pcbnew
sys.path.insert(0, os.path.dirname(__file__))
from plan_geom import sketch
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

BRD, MOD, SOL, OUT = (pg.path(x) for x in sys.argv[1:5])
M = pg.read_json(MOD); S = pg.read_json(SOL)
nets, cong, vias = sketch(M, S)
b = pcbnew.LoadBoard(BRD); MM = pcbnew.FromMM
ddr = set(M['nets'])
strip = [t for t in b.GetTracks() if t.GetNetname().split('/')[-1] in ddr]
LAYER = {'all': pcbnew.User_1, 'B': pcbnew.User_2, 'I1': pcbnew.User_3, 'I4': pcbnew.User_4}
en = b.GetEnabledLayers()
for l in LAYER.values(): en.AddLayer(l)
b.SetEnabledLayers(en)
b.SetLayerName(pcbnew.User_1, 'Route plan'); b.SetLayerName(pcbnew.User_2, 'Plan B.Cu')
b.SetLayerName(pcbnew.User_3, 'Plan In1'); b.SetLayerName(pcbnew.User_4, 'Plan In4')
def seg(layer, a, c, w=0.04):
    s = pcbnew.PCB_SHAPE(b); s.SetShape(pcbnew.SHAPE_T_SEGMENT); s.SetLayer(layer); s.SetWidth(MM(w))
    s.SetStart(pcbnew.VECTOR2I(MM(a[0]), MM(a[1]))); s.SetEnd(pcbnew.VECTOR2I(MM(c[0]), MM(c[1]))); b.Add(s)
def text(layer, s_, x, y, h=0.22):
    t = pcbnew.PCB_TEXT(b); t.SetText(s_); t.SetLayer(layer); t.SetTextSize(pcbnew.VECTOR2I(MM(h), MM(h)))
    t.SetTextThickness(MM(0.03)); t.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y))); b.Add(t)
nseg = 0
for n, pts in nets.items():
    for a, c in zip(pts[:-1], pts[1:]):
        l = a['out_layer']
        if l is None: continue
        seg(LAYER['all'], (a['x'], a['y']), (c['x'], c['y'])); seg(LAYER[l], (a['x'], a['y']), (c['x'], c['y'])); nseg += 1
    short = n.replace('DRAM_', '')
    e = pts[-1]; text(LAYER['all'], short, e['x'], e['y'] + 0.45, 0.25)
for v in vias:
    s = pcbnew.PCB_SHAPE(b); s.SetShape(pcbnew.SHAPE_T_CIRCLE); s.SetLayer(LAYER['all']); s.SetWidth(MM(0.04))
    s.SetCenter(pcbnew.VECTOR2I(MM(v['x']), MM(v['y']))); s.SetEnd(pcbnew.VECTOR2I(MM(v['x'] + 0.175), MM(v['y']))); b.Add(s)
seen = set()
for c in sorted(cong, key=lambda c: (c['y'], c['x'])):
    key = (round(c['y'], 1), tuple(c['order']))
    if key in seen: continue
    seen.add(key)
    if len(c['order']) >= 2 and len(c['order']) >= c['cap']:      # only label full gaps (the binding ones)
        text(LAYER['all'], '%s %s' % (c['layer'], ','.join(x.replace('DRAM_', '') for x in c['order'])), c['x'], c['y'] - 0.12, 0.15)
for t in strip: b.Remove(t)
b.Save(OUT)
print('sketch segments', nseg, 'via marks', len(vias), 'stripped DDR items', len(strip))
