import pcbnew, sys, heapq, collections
import satio as pg
b = pcbnew.LoadBoard(sys.argv[1]); mm = pcbnew.ToMM
NETS = pg.read_json('nets.json')
Z = {pcbnew.F_Cu: 0, pcbnew.In1_Cu: 0.2175, pcbnew.In4_Cu: 1.345, pcbnew.B_Cu: 1.5625}
def k(x, y): return (round(x, 3), round(y, 3))
def netlen(n):
    g = collections.defaultdict(list); vias = []; pts = collections.defaultdict(set)
    for t in b.GetTracks():
        if t.GetNetname().split('/')[-1] != n: continue
        if t.GetClass() == 'PCB_VIA': vias.append(k(mm(t.GetPosition().x), mm(t.GetPosition().y))); continue
        l = t.GetLayer(); a = k(mm(t.GetStart().x), mm(t.GetStart().y)); c = k(mm(t.GetEnd().x), mm(t.GetEnd().y))
        L = mm(t.GetLength()); g[(a, l)].append(((c, l), L)); g[(c, l)].append(((a, l), L)); pts[a].add(l); pts[c].add(l)
    u1 = k(NETS[n]['U1'][1], NETS[n]['U1'][2]); u2 = k(NETS[n]['U2'][1], NETS[n]['U2'][2])
    for v in vias + [u1, u2]:
        ls = list(pts[v]) + [pcbnew.B_Cu]
        isvia = v in vias
        for l1 in ls:
            for l2 in ls:
                if l1 != l2 and (isvia or pcbnew.B_Cu in (l1, l2) and v in vias):
                    g[(v, l1)].append(((v, l2), abs(Z[l1] - Z[l2])))
    src = [(u1, l) for l in pts[u1] | {pcbnew.B_Cu}]; dst = {(u2, l) for l in pts[u2] | {pcbnew.B_Cu}}
    dist = {}; h = [(0, s) for s in src]
    while h:
        d, x = heapq.heappop(h)
        if x in dist: continue
        dist[x] = d
        if x in dst: return d
        for y, w in g[x]:
            if y not in dist: heapq.heappush(h, (d + w, y))
    return None
G = {'LANE0 (ref DQS0_P, ±0.635)': ('DQS0_P', 0.635, ['D0','D1','D2','D3','D4','D5','D6','D7','DQM0','DQS0_N']),
     'LANE1 (ref DQS1_P, ±0.635)': ('DQS1_P', 0.635, ['D8','D9','D10','D11','D12','D13','D14','D15','DQM1','DQS1_N']),
     'A/C (ref CLK1_P, ±2.54)': ('CLK1_P', 2.54, ['A%d' % i for i in range(16)] + ['SDBA0','SDBA1','SDBA2','RAS_B','CAS_B','WE_B','CS0_B','SDCKE0','SDODT0','CLK1_N'])}
summary = {}
for gname, (ref, tol, ns) in G.items():
    R = netlen('DRAM_' + ref)
    rows = [(s, netlen('DRAM_' + s)) for s in ns]
    routed = [(s, L) for s, L in rows if L is not None]
    print(f'== {gname}: ref {ref} = ' + (f'{R:.2f} mm' if R else 'UNROUTED'))
    if R:
        ok = [s for s, L in routed if abs(L - R) <= tol]; bad = [(s, round(L - R, 2)) for s, L in routed if abs(L - R) > tol]
        print(f'   routed {len(routed)+1}/{len(ns)+1}; within tol {len(ok)}; out of tol {bad}')
        if ref.startswith(('DQS', 'CLK')):
            pn = netlen('DRAM_' + ref.replace('_P', '_N'))
            if pn: print(f'   P/N skew {abs(pn - R)*1000/25.4:.1f} mil')
    print('   lengths: ' + ', '.join(f'{s} {L:.1f}' for s, L in routed))
    print('   unrouted: ' + ', '.join(s for s, L in rows if L is None))
r = netlen('DRAM_RESET_B'); print('RESET_B', 'UNROUTED' if r is None else f'{r:.2f}')
