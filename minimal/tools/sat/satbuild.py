"""Board build shared by build.py (v4), build5.py and build7.py (run with kpy.sh): adds the selected option geometry
and the gap legs of a solution to the board.

  kpy.sh buildN.py in.kicad_pcb sol.json opts.json gap.json out.kicad_pcb

v4 option segments carry no width (W = 0.09 mm); v5/v7 segments carry the half-width as s[5]. Gap legs are
[x1, y1, x2, y2] on the net's solution layer (v4/v5) or [layer, x1, y1, x2, y2] (v7, which also adds swap vias).
"""
import sys

import pcbnew

import satio as pg

MM = pcbnew.FromMM
W = 0.09
LAYERS = {'B': pcbnew.B_Cu, 'I1': pcbnew.In1_Cu, 'I4': pcbnew.In4_Cu}


def build(argv, seg_width, gap_layer_per_segment=False, swap_vias=False, layers=LAYERS):
    b = pcbnew.LoadBoard(pg.path(argv[1]))
    sol, opts, gap = (pg.read_json(p) for p in argv[2:5])
    nets = {str(k): v for k, v in b.GetNetsByName().items()}
    ok_nets = [n for n in sol['routed'] if n in gap['gap']]
    count = {'tracks': 0, 'vias': 0}

    def net(n):
        return nets[[k for k in nets if k.split('/')[-1] == n][0]]

    def track(n, l, x1, y1, x2, y2, w=W):
        if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6:
            return
        t = pcbnew.PCB_TRACK(b)
        t.SetLayer(layers[l])
        t.SetWidth(MM(w))
        t.SetNet(net(n))
        t.SetStart(pcbnew.VECTOR2I(MM(x1), MM(y1)))
        t.SetEnd(pcbnew.VECTOR2I(MM(x2), MM(y2)))
        b.Add(t)
        count['tracks'] += 1

    def via(n, x, y):
        v = pcbnew.PCB_VIA(b)
        v.SetViaType(pcbnew.VIATYPE_THROUGH)
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        v.SetWidth(MM(0.35))
        v.SetDrill(MM(0.15))
        v.SetNet(net(n))
        v.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y)))
        b.Add(v)
        count['vias'] += 1

    for k in sol['sel']:
        o = opts['opts'][k]
        if o['net'] not in ok_nets:
            continue
        for s in o['segs']:
            track(o['net'], s[0], s[1], s[2], s[3], s[4], *seg_width(s))
        for v in o['vias']:
            via(o['net'], v[0], v[1])
    for n in ok_nets:
        for s in gap['gap'][n]:
            if gap_layer_per_segment:
                track(n, s[0], *s[1:])
            else:
                track(n, sol['layer'][n], *s)
    if swap_vias:
        for x, y, n in gap.get('swapvias', []):
            if n in ok_nets:
                via(n, x, y)
    b.Save(pg.path(argv[5]))
    print('nets', len(ok_nets), 'tracks', count['tracks'], 'vias', count['vias'])


def no_width(_s):
    return ()


def half_width(s):
    return (round(2 * s[5], 4),)


if __name__ == '__main__':
    sys.exit('run build.py, build5.py or build7.py')
