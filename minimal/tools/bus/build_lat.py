"""Write a lattice/LP routing solution onto a copy of the board.

usage: kpy_geo.sh build_lat.py board_in.kicad_pcb lat.json sol.json board_out.kicad_pcb [--keep-other]
  Removes every DDR signal track/via on B/In1/In4 (keeps F.Cu terminator stubs and the VIPs they land on), then
  adds the solution: polylines per net and layer (collinear segments merged), 0.076 mm inside the fan-out fields,
  0.1 mm in the gap, vias 0.35/0.15 at layer changes and VIPs at balls.
  sol.json nets[n] either has lattice nodes {j1,j2,x,layer,vias} (solve_lat) or explicit
  {segs:[[layer,[x,y],[x,y]],...], vias:[[x,y],...]} (geomopt).
"""
import sys, json, math, os
import pcbnew
sys.path.insert(0, __import__('os').path.dirname(__file__))
from features import merge_collinear

LNAME = {'B': pcbnew.B_Cu, 'I1': pcbnew.In1_Cu, 'I4': pcbnew.In4_Cu, 'F': pcbnew.F_Cu}
MM = pcbnew.FromMM


def isddr(n):
    return 'DRAM_' in n and 'VREF' not in n and 'ZQ' not in n


def node_paths(L, sol):
    """lattice solution -> {net: [(layer, [pts...]), ...], vias: [(x,y)]}"""
    X0, Y0, ST = L['X0'], L['Y0'], L['STEP']
    G0, G1 = L['GAP_Y0'], L['GAP_Y1']
    ys = sol['ys']
    out = {}
    for n, p in sol['nets'].items():
        if 'segs' in p:                      # explicit geometry (geomopt.py)
            out[n] = dict(segs=[(l, tuple(a_), tuple(b_)) for l, a_, b_ in p['segs']], vias=[tuple(v) for v in p['vias']])
            continue
        j1, j2 = p['j1'], p['j2']
        pts = []
        for q, j in enumerate(range(j1, j2 + 1)):
            pts.append((round(X0 + ST * p['x'][q], 4), ys[j]))
        segs = []          # (layer, p0, p1) with band steps split 45 deg first
        for q in range(len(pts) - 1):
            (xa, ya), (xb, yb) = pts[q], pts[q + 1]
            l = p['layer'][q]
            if yb - ya > ST * 1.5 and abs(xb - xa) > 1e-9:
                mid = (xb, round(ya + abs(xb - xa), 4))
                segs += [(l, (xa, ya), mid), (l, mid, (xb, yb))]
            else:
                segs.append((l, (xa, ya), (xb, yb)))
        vias = [pts[j - j1] for j in p['vias']]
        out[n] = dict(segs=segs, vias=vias)
    return out


def main(bin_, latp, solp, bout, keep_other=False):
    L = json.load(open(latp)); sol = json.load(open(solp))
    G0, G1 = L['GAP_Y0'], L['GAP_Y1']
    b = pcbnew.LoadBoard(bin_)
    fixed = {(n.split('/')[-1], tuple(xy)) for n, v in L['fixed_vip'].items() for xy in v}
    fixed_xy = set()
    for n, v in L['fixed_vip'].items():
        for i, r in v:
            fixed_xy.add((round(L['X0'] + L['STEP'] * i, 3), round(L['Y0'] + L['STEP'] * r, 3)))
    RIP = set(sol['nets']) | {x if x.startswith('DRAM_') else 'DRAM_' + x
                              for x in os.environ.get('RIP_NETS', '').split(',') if x}
    rm = []
    for t in b.GetTracks():
        n = t.GetNetname()
        if not isddr(n):
            continue
        if keep_other and n.split('/')[-1] not in RIP:
            continue                                  # --keep-other: only nets in the solution (+ RIP_NETS) are ripped
        if t.GetClass() == 'PCB_VIA':
            xy = (round(pcbnew.ToMM(t.GetPosition().x), 3), round(pcbnew.ToMM(t.GetPosition().y), 3))
            if xy in fixed_xy:
                continue
            rm.append(t)
        elif t.GetLayer() in (pcbnew.B_Cu, pcbnew.In1_Cu, pcbnew.In4_Cu):
            rm.append(t)
    for t in rm:
        b.Remove(t)
    nets = {str(k).split('/')[-1]: v for k, v in b.GetNetsByName().items()}
    paths = node_paths(L, sol)
    ntr = nvi = 0
    for n, p in paths.items():
        net = nets[n]
        # group consecutive segments by layer, merge collinear, emit with region width
        segs = p['segs']
        runs, cur = [], None
        for l, a_, b_ in segs:
            if cur and cur[0] == l and cur[1][-1] == a_:
                cur[1].append(b_)
            else:
                cur = [l, [a_, b_]]; runs.append(cur)
        for l, pts in runs:
            pts = merge_collinear(pts)
            for (xa, ya), (xb, yb) in zip(pts, pts[1:]):
                # split at the field/gap boundaries so width changes only there (on whatever segment crosses)
                cuts = sorted({ya, yb} | {y for y in (G0, G1) if min(ya, yb) < y < max(ya, yb)})
                for y0, y1 in zip(cuts, cuts[1:]):
                    f0 = (y0 - ya) / (yb - ya) if yb != ya else 0
                    f1 = (y1 - ya) / (yb - ya) if yb != ya else 1
                    p0 = (xa + f0 * (xb - xa), y0); p1 = (xa + f1 * (xb - xa), y1)
                    w = 0.1 if (G0 - 1e-6 <= min(y0, y1) and max(y0, y1) <= G1 + 1e-6) else 0.076
                    tr = pcbnew.PCB_TRACK(b)
                    tr.SetStart(pcbnew.VECTOR2I(MM(p0[0]), MM(p0[1]))); tr.SetEnd(pcbnew.VECTOR2I(MM(p1[0]), MM(p1[1])))
                    tr.SetWidth(MM(w)); tr.SetLayer(LNAME[l]); tr.SetNet(net); b.Add(tr); ntr += 1
        for (x, y) in p['vias']:
            if (round(x, 3), round(y, 3)) in fixed_xy:
                continue
            v = pcbnew.PCB_VIA(b); v.SetViaType(pcbnew.VIATYPE_THROUGH)
            v.SetPosition(pcbnew.VECTOR2I(MM(x), MM(y))); v.SetWidth(MM(0.35)); v.SetDrill(MM(0.15))
            v.SetNet(net); b.Add(v); nvi += 1
    b.Save(bout)
    print('removed', len(rm), 'added tracks', ntr, 'vias', nvi)


if __name__ == '__main__':
    main(*sys.argv[1:5], keep_other='--keep-other' in sys.argv)
