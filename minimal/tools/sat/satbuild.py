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


class Builder:
    """One board, the solution / options / gap files named on the command line, and the tracks and vias added."""

    def __init__(self, argv, layers):
        self.board = pcbnew.LoadBoard(pg.path(argv[1]))
        self.sol, self.opts, self.gap = (pg.read_json(p) for p in argv[2:5])
        self.out = argv[5]
        self.layers = layers
        self.nets = {str(k): v for k, v in self.board.GetNetsByName().items()}
        self.ok_nets = [n for n in self.sol['routed'] if n in self.gap['gap']]
        self.tracks = self.vias = 0

    def net(self, n):
        return self.nets[[k for k in self.nets if k.split('/')[-1] == n][0]]

    def track(self, n, l, x1, y1, x2, y2, w=W):
        if abs(x1 - x2) < 1e-6 and abs(y1 - y2) < 1e-6:
            return
        t = pcbnew.PCB_TRACK(self.board)
        t.SetLayer(self.layers[l])
        t.SetWidth(MM(w))
        t.SetNet(self.net(n))
        t.SetStart(pcbnew.VECTOR2I(MM(x1), MM(y1)))
        t.SetEnd(pcbnew.VECTOR2I(MM(x2), MM(y2)))
        self.board.Add(t)
        self.tracks += 1

    def via(self, n, x, y):
        v = pcbnew.PCB_VIA(self.board)
        v.SetViaType(pcbnew.VIATYPE_THROUGH)
        v.SetLayerPair(pcbnew.F_Cu, pcbnew.B_Cu)
        v.SetWidth(MM(0.35))
        v.SetDrill(MM(0.15))
        v.SetNet(self.net(n))
        v.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y)))
        self.board.Add(v)
        self.vias += 1

    def add_options(self, seg_width):
        for k in self.sol['sel']:
            o = self.opts['opts'][k]
            if o['net'] not in self.ok_nets:
                continue
            for s in o['segs']:
                self.track(o['net'], s[0], s[1], s[2], s[3], s[4], *seg_width(s))
            for v in o['vias']:
                self.via(o['net'], v[0], v[1])

    def add_gap(self, layer_per_segment):
        for n in self.ok_nets:
            for s in self.gap['gap'][n]:
                if layer_per_segment:
                    self.track(n, s[0], *s[1:])
                else:
                    self.track(n, self.sol['layer'][n], *s)

    def add_swap_vias(self):
        for x, y, n in self.gap.get('swapvias', []):
            if n in self.ok_nets:
                self.via(n, x, y)

    def save(self):
        self.board.Save(pg.path(self.out))
        print('nets', len(self.ok_nets), 'tracks', self.tracks, 'vias', self.vias)


def build(argv, seg_width, gap_layer_per_segment=False, swap_vias=False, layers=LAYERS):
    b = Builder(argv, layers)
    b.add_options(seg_width)
    b.add_gap(gap_layer_per_segment)
    if swap_vias:
        b.add_swap_vias()
    b.save()


def no_width(_s):
    return ()


def half_width(s):
    return (round(2 * s[5], 4),)


if __name__ == '__main__':
    sys.exit('run build.py, build5.py or build7.py')
