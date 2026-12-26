"""v7 board build: option geometry + gap legs (layer per segment) + swap vias.
usage: kpy.sh build7.py in.kicad_pcb sol.json opts.json gap.json out.kicad_pcb"""
import pcbnew, sys
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
b = pcbnew.LoadBoard(pg.path(sys.argv[1])); SOL = pg.read_json(sys.argv[2]); D = pg.read_json(sys.argv[3]); GAP = pg.read_json(sys.argv[4])
MM = pcbnew.FromMM
LY = {'B': pcbnew.B_Cu, 'I1': pcbnew.In1_Cu, 'I4': pcbnew.In4_Cu, 'F': pcbnew.F_Cu}
nets = {str(k): v for k, v in b.GetNetsByName().items()}
def net(n): return nets[[k for k in nets if k.split('/')[-1] == n][0]]
W = 0.09
ok_nets = [n for n in SOL['routed'] if n in GAP['gap']]
nt = nv = 0
def track(n, l, x1, y1, x2, y2, w=W):
    global nt
    if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6: return
    t = pcbnew.PCB_TRACK(b); t.SetLayer(LY[l]); t.SetWidth(MM(w)); t.SetNet(net(n))
    t.SetStart(pcbnew.VECTOR2I(MM(x1), MM(y1))); t.SetEnd(pcbnew.VECTOR2I(MM(x2), MM(y2))); b.Add(t); nt += 1
def via(n, x, y):
    global nv
    v = pcbnew.PCB_VIA(b); v.SetViaType(pcbnew.VIATYPE_THROUGH); v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
    v.SetWidth(MM(0.35)); v.SetDrill(MM(0.15)); v.SetNet(net(n)); v.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y))); b.Add(v); nv += 1
for k in SOL['sel']:
    o = D['opts'][k]
    if o['net'] not in ok_nets: continue
    for s in o['segs']: track(o['net'], s[0], s[1], s[2], s[3], s[4], round(2 * s[5], 4))
    for v in o['vias']: via(o['net'], v[0], v[1])
for n in ok_nets:
    for s in GAP['gap'][n]: track(n, s[0], *s[1:])
for x, y, n in GAP.get('swapvias', []):
    if n in ok_nets: via(n, x, y)
b.Save(pg.path(sys.argv[5]))
print('nets', len(ok_nets), 'tracks', nt, 'vias', nv)
