"""Apply power-via fan-out modifications in a BGA field (via sharing / relocation) to a copy of the board.

usage: kpy_geo.sh fieldmod.py board_in.kicad_pcb spec.json board_out.kicad_pcb
spec.json:
  {"remove_vias":   [[x, y], ...],                       # vias / VIPs at these points (any net) are deleted
   "remove_tracks": [[layer, x1, y1, x2, y2], ...],      # tracks with exactly these endpoints (either order)
   "add_vias":      [[x, y, net, d, drill], ...],
   "add_tracks":    [[layer, net, width, [[x, y], ...]], ...]}   # polyline -> segments
Net names may be short (suffix match).  Every power ball whose via is removed must be re-connected by an
add_tracks strap; check with DRC (unconnected items) afterwards.
"""
import sys
import pcbnew
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

MM, mm = pcbnew.FromMM, pcbnew.ToMM
LAY = {'B': pcbnew.B_Cu, 'F': pcbnew.F_Cu, 'I1': pcbnew.In1_Cu, 'I4': pcbnew.In4_Cu}


def near(p, x, y, tol=0.005):
    return abs(mm(p.x) - x) < tol and abs(mm(p.y) - y) < tol


def main(bin_, spec_p, bout):
    b = pcbnew.LoadBoard(pg.path(bin_))
    spec = pg.read_json(spec_p)
    nets = {str(k): v for k, v in b.GetNetsByName().items()}

    def net(n):
        if n in nets:
            return nets[n]
        c = [k for k in nets if k.split('/')[-1] == n]
        assert len(c) == 1, (n, c)
        return nets[c[0]]

    dele = []
    for t in b.GetTracks():
        if t.GetClass() == 'PCB_VIA':
            if any(near(t.GetPosition(), x, y) for x, y in spec.get('remove_vias', [])):
                dele.append(t)
        else:
            for l, x1, y1, x2, y2 in spec.get('remove_tracks', []):
                if t.GetLayer() == LAY[l] and ((near(t.GetStart(), x1, y1) and near(t.GetEnd(), x2, y2)) or
                                                (near(t.GetStart(), x2, y2) and near(t.GetEnd(), x1, y1))):
                    dele.append(t)
    nrv = sum(1 for t in dele if t.GetClass() == 'PCB_VIA')
    for t in dele:
        b.Remove(t)
    for x, y, n, d, dr in spec.get('add_vias', []):
        v = pcbnew.PCB_VIA(b)
        v.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y)))
        v.SetWidth(MM(d)); v.SetDrill(MM(dr)); v.SetNet(net(n))
        b.Add(v)
    nt = 0
    for l, n, w, pts in spec.get('add_tracks', []):
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            t = pcbnew.PCB_TRACK(b)
            t.SetLayer(LAY[l]); t.SetWidth(MM(w)); t.SetNet(net(n))
            t.SetStart(pcbnew.VECTOR2I(MM(x1), MM(y1))); t.SetEnd(pcbnew.VECTOR2I(MM(x2), MM(y2)))
            b.Add(t); nt += 1
    b.Save(pg.path(bout))
    print(f'removed {nrv} vias, {len(dele) - nrv} tracks; added {len(spec.get("add_vias", []))} vias, {nt} segments')


if __name__ == '__main__':
    main(*sys.argv[1:4])
