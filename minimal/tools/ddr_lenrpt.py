"""DDR3 U1->U2 length / skew report.

usage:  minimal/tools/kpy.sh minimal/tools/ddr_lenrpt.py minimal/rex.kicad_pcb [--json out.json]

Per net: routed U1->U2 length (shortest copper path: track length + via barrel span
between the layers actually used), via count, layers, skew vs the group reference and
PASS/FAIL.  Groups: lane 0 vs DQS0_P, lane 1 vs DQS1_P (+-25 mil), A/C/CTL vs CLK1_P
(+-100 mil), P/N skew of DQS0/DQS1/CLK1 (<=5 mil).  Via-in-pad (via centred in a ball)
counts as a via.  Unrouted nets are listed, never fatal.  Nets with >2 vias are flagged.
"""
import pcbnew, sys, math, heapq, collections
import os
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pathguard as pg

MIL = 0.0254
# copper z (mm from top) for the 6-layer stackup F|0.2|In1|0.3|In2|0.475|In3|0.3|In4|0.2|B (0.0175 cu)
Z = {pcbnew.F_Cu: 0.0, pcbnew.In1_Cu: 0.2175, pcbnew.In2_Cu: 0.535, pcbnew.In3_Cu: 1.0275,
     pcbnew.In4_Cu: 1.345, pcbnew.B_Cu: 1.5625}
LN = {pcbnew.F_Cu: 'F', pcbnew.In1_Cu: 'In1', pcbnew.In2_Cu: 'In2', pcbnew.In3_Cu: 'In3',
      pcbnew.In4_Cu: 'In4', pcbnew.B_Cu: 'B'}

LANE0 = ['D%d' % i for i in range(8)] + ['DQM0', 'DQS0_N']
LANE1 = ['D%d' % i for i in range(8, 16)] + ['DQM1', 'DQS1_N']
AC = ['A%d' % i for i in range(16)] + ['SDBA0', 'SDBA1', 'SDBA2', 'RAS_B', 'CAS_B', 'WE_B',
                                       'CS0_B', 'SDCKE0', 'SDODT0', 'CLK1_N']
GROUPS = [('LANE0', 'DQS0_P', 25.0, LANE0), ('LANE1', 'DQS1_P', 25.0, LANE1), ('A/C', 'CLK1_P', 100.0, AC)]
PAIRS = [('DQS0_P', 'DQS0_N'), ('DQS1_P', 'DQS1_N'), ('CLK1_P', 'CLK1_N')]
PN_TOL = 5.0


def main():
    brd = pg.path(sys.argv[1])
    b = pcbnew.LoadBoard(brd)
    mm = pcbnew.ToMM

    # net short name -> full net name, pads on U1/U2
    pads = collections.defaultdict(dict)
    for ref in ('U1', 'U2'):
        for p in b.FindFootprintByReference(ref).Pads():
            nm = p.GetNetname()
            short = nm.split('/')[-1]
            if short.startswith('DRAM_'):
                pads[short[5:]][ref] = (mm(p.GetPosition().x), mm(p.GetPosition().y),
                                        mm(p.GetBoundingBox().GetWidth()) / 2 + 1e-3)
    bynet = collections.defaultdict(lambda: {'trk': [], 'via': []})
    for t in b.GetTracks():
        short = t.GetNetname().split('/')[-1]
        if not short.startswith('DRAM_'):
            continue
        n = short[5:]
        if t.GetClass() == 'PCB_VIA':
            bynet[n]['via'].append((mm(t.GetPosition().x), mm(t.GetPosition().y), mm(t.GetWidth(pcbnew.F_Cu)) / 2 + 1e-3))
        else:
            bynet[n]['trk'].append((t.GetLayer(), mm(t.GetStart().x), mm(t.GetStart().y),
                                    mm(t.GetEnd().x), mm(t.GetEnd().y), mm(t.GetLength())))

    def k(x, y):
        return (round(x, 4), round(y, 4))

    def netlen(n):
        """returns (length_mm, vias_on_path, layers_on_path) or None"""
        if n not in pads or 'U1' not in pads[n] or 'U2' not in pads[n]:
            return None
        d = bynet.get(n)
        if not d or not (d['trk'] or d['via']):
            return None
        g = collections.defaultdict(list)
        ends = collections.defaultdict(set)          # point -> layers with a track end there
        for (l, x1, y1, x2, y2, L) in d['trk']:
            a, c = (k(x1, y1), l), (k(x2, y2), l)
            g[a].append((c, L, 0)); g[c].append((a, L, 0))
            ends[k(x1, y1)].add(l); ends[k(x2, y2)].add(l)
        # vias: join every layer that has a track end within the via pad (barrel span cost, 1 via)
        for (vx, vy, r) in d['via']:
            near = [(p, l) for p, ls in ends.items() for l in ls if math.hypot(p[0] - vx, p[1] - vy) <= r]
            hub = (k(vx, vy), 'via')
            for (p, l) in near:
                g[(p, l)].append((hub, Z[l], 1)); g[hub].append(((p, l), -Z[l], 0))
        # ball pads (B.Cu): join track ends inside the ball, or a via-in-pad centred in it
        term = {}
        for ref in ('U1', 'U2'):
            px, py, r = pads[n][ref]
            node = (('pad', ref), pcbnew.B_Cu)
            term[ref] = node
            for p, ls in ends.items():
                if pcbnew.B_Cu in ls and math.hypot(p[0] - px, p[1] - py) <= r:
                    g[node].append(((p, pcbnew.B_Cu), 0, 0)); g[(p, pcbnew.B_Cu)].append((node, 0, 0))
            for (vx, vy, vr) in d['via']:
                if math.hypot(vx - px, vy - py) <= r:                 # via-in-pad
                    hub = (k(vx, vy), 'via')
                    g[node].append((hub, 0, 1)); g[hub].append((node, 0, 0))
        # Dijkstra on (length, vias); via hub edges: entering costs +Z[l_in] , leaving -Z[l_out] -> |dz| if
        # we route through the hub with the larger z on entry; enforce non-negative by state = (node, z_in)
        src, dst = term['U1'], term['U2']
        best = {}
        h = [(0.0, 0, 0, src, None)]
        while h:
            dist, nv, _, node, zin = heapq.heappop(h)
            key = (node, zin)
            if key in best:
                continue
            best[key] = (dist, nv)
            if node == dst:
                lay = set()
                return dist, nv, lay
            for (m, w, isv) in g[node]:
                if isinstance(m[1], str):                              # into a via hub
                    zl = Z[node[1]] if node[1] in Z else Z[pcbnew.B_Cu]
                    heapq.heappush(h, (dist, nv + isv, id(m), m, zl))
                elif isinstance(node[1], str):                         # out of a via hub
                    zl = Z[m[1]] if m[1] in Z else Z[pcbnew.B_Cu]
                    zi = zin if zin is not None else Z[pcbnew.B_Cu]
                    heapq.heappush(h, (dist + abs(zl - zi), nv, id(m), m, None))
                else:
                    heapq.heappush(h, (dist + w, nv, id(m), m, None))
        return None

    def info(n):
        r = netlen(n)
        if r is None:
            return None
        L, nv, _ = r
        d = bynet[n]
        lay = sorted({LN[t[0]] for t in d['trk']}, key=lambda s: 'F In1 In2 In3 In4 B'.split().index(s))
        return {'len': L, 'vias': nv, 'net_vias': len(d['via']), 'layers': lay}

    out = {'groups': {}, 'pairs': {}, 'unrouted': []}
    allnets = set(LANE0 + LANE1 + AC + [g[1] for g in GROUPS] + ['RESET_B'])
    res = {n: info(n) for n in sorted(allnets)}
    out['unrouted'] = sorted(n for n, v in res.items() if v is None)
    nrout = sum(1 for v in res.values() if v)
    print(f'DDR nets routed U1->U2: {nrout}/{len(allnets)}   unrouted: {", ".join(out["unrouted"]) or "-"}')

    for gname, ref, tol, members in GROUPS:
        R = res.get(ref)
        print(f'\n== {gname}  ref {ref} = ' + (f'{R["len"]:.3f} mm' if R else 'UNROUTED') + f'   tol +-{tol:.0f} mil')
        grp = {'ref': ref, 'ref_len': R['len'] if R else None, 'tol_mil': tol, 'nets': {}}
        longest = max([res[n]['len'] for n in [ref] + members if res.get(n)] or [0])
        npass = nfail = 0
        for n in [ref] + members:
            v = res.get(n)
            if v is None:
                print(f'   {n:8s}  UNROUTED'); grp['nets'][n] = None; continue
            flag = '  >2 VIAS' if v['vias'] > 2 else ''
            if R:
                sk = (v['len'] - R['len']) / MIL
                ok = abs(sk) <= tol
                npass += ok; nfail += (not ok)
                grow = (longest - v['len'])
                print(f'   {n:8s} {v["len"]:7.3f} mm  skew {sk:+7.1f} mil  {"PASS" if ok else "FAIL"}  '
                      f'vias {v["vias"]}  {"/".join(v["layers"]):8s} grow-to-longest {grow:5.2f} mm{flag}')
                grp['nets'][n] = dict(v, skew_mil=round(sk, 1), ok=ok, grow_mm=round(grow, 3))
            else:
                print(f'   {n:8s} {v["len"]:7.3f} mm  (no ref)  vias {v["vias"]}{flag}')
                grp['nets'][n] = dict(v)
        if R:
            print(f'   -> {npass} pass, {nfail} fail; longest {longest:.3f} mm '
                  f'(tune every net up to the longest, ref included, then hold +-{tol:.0f} mil)')
        grp['longest'] = longest
        out['groups'][gname] = grp

    print('\n== P/N skew (<= 5 mil)')
    for p, nn in PAIRS:
        a, c = res.get(p), res.get(nn)
        if a and c:
            sk = abs(a['len'] - c['len']) / MIL
            print(f'   {p[:-2]:6s} P {a["len"]:.3f}  N {c["len"]:.3f}  skew {sk:6.1f} mil  {"PASS" if sk <= PN_TOL else "FAIL"}')
            out['pairs'][p[:-2]] = {'p': a['len'], 'n': c['len'], 'skew_mil': round(sk, 1), 'ok': sk <= PN_TOL}
        else:
            print(f'   {p[:-2]:6s} UNROUTED')
    r = res.get('RESET_B')
    print('\nRESET_B (async, not matched):', 'UNROUTED' if r is None else f'{r["len"]:.3f} mm')
    if '--json' in sys.argv:
        pg.write_json(sys.argv[sys.argv.index('--json') + 1], out, indent=1)


if __name__ == '__main__':
    main()
