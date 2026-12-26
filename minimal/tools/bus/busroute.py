"""Bus router: route a group of nets as parallel lanes with regular 0/45/90 deg geometry.

Spec (JSON, one or more buses):
{
 "board": "rex.kicad_pcb",                 # optional, used for obstacles and writing
 "buses": [{
   "name": "lane0", "layer": "I1",          # B / I1 / I4
   "nets": ["DRAM_D0", "DRAM_D1", ...],     # left -> right as seen travelling +y (U1 -> U2)
   "pitch": 0.2,                            # track + space in the bus run (0.19 only where needed)
   "width": 0.1, "fan_width": 0.076,        # bus width; fan-in/out width (neck-down at the bus entry)
   "start": [[x,y], ...],                   # terminal per net at the U1 end (via / VIP positions)
   "end":   [[x,y], ...],                   # terminal per net at the U2 end
   "spine": [[x,y], ...],                   # optional: polyline of vertical / 45 deg segments (bus centre)
   "corridor": [xmin, xmax],                # used by auto spine
   "pairs": [["DRAM_DQS0_P","DRAM_DQS0_N"]], "pair_pitch": 0.25,
   "meander": {"y": 115.0, "amp": 0.6, "length": 1.0}      # optional bus-wide meander hook
 }]
}
Each net: terminal -> comb leg (one vertical + one 45 deg jog) -> bus slot (k-(N-1)/2)*pitch offset of the
spine with mitred concentric corners -> comb leg -> terminal.  Spine auto-mode picks the fewest-bend spine
(straight, or vertical / one 45 deg shift / vertical) whose swept envelope clears all obstacles, scanning the
shift position.  Clearance is checked exactly (shapely) against board copper and between buses.

usage:
  kpy_geo.sh busroute.py spec.json --check            # build + check only, print report
  kpy_geo.sh busroute.py spec.json --write out.kicad_pcb
"""
import sys, math, argparse
import shapely
from shapely import STRtree
sys.path.insert(0, __import__('os').path.dirname(__file__))
import features as F
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

CLR = 0.09


def load_obstacles(board, exclude_nets=()):
    import pcbnew
    b = pcbnew.LoadBoard(pg.path(board)); mm = pcbnew.ToMM
    L = {pcbnew.F_Cu: 'F', pcbnew.B_Cu: 'B', pcbnew.In1_Cu: 'I1', pcbnew.In4_Cu: 'I4'}
    obs = []
    for t in b.GetTracks():
        n = t.GetNetname().split('/')[-1]
        if n in exclude_nets:
            continue
        if t.GetClass() == 'PCB_VIA':
            # effective radius covers both pad clearance (0.09) and hole clearance (0.2): r = max(pad, drill/2 + 0.11)
            r = max(mm(t.GetWidth(pcbnew.F_Cu)) / 2, mm(t.GetDrill()) / 2 + 0.11)
            g = shapely.Point(mm(t.GetPosition().x), mm(t.GetPosition().y)).buffer(r)
            for l in L.values():
                obs.append((g, n, l))
        elif t.GetLayer() in L:
            g = shapely.LineString([(mm(t.GetStart().x), mm(t.GetStart().y)), (mm(t.GetEnd().x), mm(t.GetEnd().y))]
                                   ).buffer(mm(t.GetWidth()) / 2)
            obs.append((g, n, L[t.GetLayer()]))
    for fp in b.GetFootprints():
        for p in fp.Pads():
            n = p.GetNetname().split('/')[-1]
            bb = p.GetBoundingBox()
            g = shapely.box(mm(bb.GetLeft()), mm(bb.GetTop()), mm(bb.GetRight()), mm(bb.GetBottom()))
            if p.GetDrillSize().x > 0:
                g = g.union(shapely.Point(mm(p.GetPosition().x), mm(p.GetPosition().y)).buffer(mm(p.GetDrillSize().x) / 2 + 0.11))
            if fp.GetReference() in ('U1', 'U2'):
                g = shapely.Point(mm(p.GetPosition().x), mm(p.GetPosition().y)).buffer(mm(p.GetSize().x) / 2)
            for k, l in L.items():
                if p.IsOnLayer(k):
                    obs.append((g, n, l))
    return obs


def envelope(spine, n, pitch, w):
    half = (n - 1) / 2 * pitch + w / 2
    return shapely.LineString(spine).buffer(half, cap_style='flat', join_style='mitre', mitre_limit=3)


def auto_spine(bus, obs):
    """fewest-bend spine: straight if possible, else vertical / 45 deg shift / vertical, shift y scanned"""
    N = len(bus['nets']); p = bus['pitch']; w = bus.get('width', 0.1)
    sx = sum(t[0] for t in bus['start']) / N
    ex = sum(t[0] for t in bus['end']) / N
    slots = [(k - (N - 1) / 2) * p for k in range(N)]
    need_s = max(abs(sx + s_ - t[0]) for s_, t in zip(slots, bus['start'])) + N * 0.25 + 0.3   # comb height
    need_e = max(abs(ex + s_ - t[0]) for s_, t in zip(slots, bus['end'])) + N * 0.25 + 0.3
    sy = max(t[1] for t in bus['start']) + need_s
    ey = min(t[1] for t in bus['end']) - need_e
    lay = bus['layer']
    rel = [g for g, n, l in obs if l == lay and n not in bus['nets']]
    tree = STRtree([g.buffer(CLR) for g in rel]) if rel else None
    def clear(sp):
        if tree is None:
            return True
        return len(tree.query(envelope(sp, N, p, w), predicate='intersects')) == 0
    if abs(ex - sx) < 1e-6:
        sp = [(sx, sy), (sx, ey)]
        return sp if clear(sp) else None
    d = ex - sx
    if abs(d) > ey - sy:
        raise ValueError(f"{bus['name']}: lateral shift {abs(d):.2f} > available {ey - sy:.2f}")
    best = None
    y0 = sy
    while y0 + abs(d) <= ey + 1e-9:
        sp = [(sx, sy), (sx, y0), (ex, y0 + abs(d)), (ex, ey)]
        sp = F.merge_collinear(sp)
        if clear(sp):
            mid = (sy + ey - abs(d)) / 2
            if best is None or abs(y0 - mid) < abs(best[0] - mid):
                best = (y0, sp)
        y0 += 0.05
    return best[1] if best else None


def build_bus(bus, obs=()):
    N = len(bus['nets']); p = bus['pitch']; w = bus.get('width', 0.1); fw = bus.get('fan_width', 0.076)
    spine = [tuple(q) for q in bus['spine']] if bus.get('spine') else auto_spine(bus, obs)
    if spine is None:
        raise ValueError(f"{bus['name']}: no clear spine")
    f = F.bus(bus['nets'], spine, bus['layer'], p, w, pairs=[tuple(x) for x in bus.get('pairs', [])],
              pair_pitch=bus.get('pair_pitch'))
    # lane end points (bus slots at the spine ends)
    tops = {}; bots = {}
    for t in f.tracks:
        tops.setdefault(t.net, (t.x1, t.y1)); bots[t.net] = (t.x2, t.y2)
    # comb fan-in (start terminals -> slots) and fan-out (slots -> end terminals, mirrored in y)
    nets = bus['nets']
    stag = N * (fw + CLR + 0.01) * math.sqrt(2) + 0.05          # worst-case corner stagger of the comb
    fin = F.comb(nets, [tuple(q) for q in bus['start']], min(tops[n][1] for n in nets) - stag,
                 [tops[n][0] for n in nets], bus['layer'], w=fw)
    # lanes may start lower than the comb's bus line: join vertically
    extra = []
    for n in nets:
        if fin.y_bus < tops[n][1] - 1e-9:
            extra += F.polyline_tracks([(tops[n][0], fin.y_bus), tops[n]], n, bus['layer'], fw)
    mir = lambda q: (q[0], -q[1])
    fout_m = F.comb(nets, [mir(q) for q in bus['end']], -max(bots[n][1] for n in nets) - stag,
                    [bots[n][0] for n in nets], bus['layer'], w=fw)
    fout = F.Feature('comb_out', [F.Track(t.net, t.layer, t.x1, -t.y1, t.x2, -t.y2, t.w) for t in fout_m.tracks])
    for n in nets:
        if -fout_m.y_bus > bots[n][1] + 1e-9:
            extra += F.polyline_tracks([bots[n], (bots[n][0], -fout_m.y_bus)], n, bus['layer'], fw)
    out = f + fin + fout + F.Feature('join', extra)
    if bus.get('meander'):
        out.meander_hook = bus['meander']
    out.spine = spine
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('spec'); ap.add_argument('--check', action='store_true'); ap.add_argument('--write')
    a = ap.parse_args()
    spec = pg.read_json(a.spec)
    nets_all = {n for b in spec['buses'] for n in b['nets']}
    obs = load_obstacles(spec['board'], {n.split('/')[-1] for n in nets_all}) if spec.get('board') else []
    feats = []
    for bs in spec['buses']:
        f = build_bus(bs, obs)
        feats.append(f)
        print(f"{bs['name']}: {len(bs['nets'])} lanes on {bs['layer']} pitch {bs['pitch']} spine {len(f.spine) - 2} bends")
    bad = F.check(feats, obs)
    print('clearance violations', len(bad))
    for v in bad[:20]:
        print('  ', v)
    if a.write and not bad:
        import pcbnew
        b = pcbnew.LoadBoard(pg.path(spec['board']))
        nets = {str(k).split('/')[-1]: v for k, v in b.GetNetsByName().items()}
        LN = {'B': pcbnew.B_Cu, 'I1': pcbnew.In1_Cu, 'I4': pcbnew.In4_Cu}
        for f in feats:
            for t in f.tracks:
                tr = pcbnew.PCB_TRACK(b)
                tr.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(t.x1), pcbnew.FromMM(t.y1)))
                tr.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(t.x2), pcbnew.FromMM(t.y2)))
                tr.SetWidth(pcbnew.FromMM(t.w)); tr.SetLayer(LN[t.layer]); tr.SetNet(nets[t.net.split('/')[-1]]); b.Add(tr)
        out = pg.path(a.write)
        b.Save(out)
        print('written', out)


if __name__ == '__main__':
    main()
