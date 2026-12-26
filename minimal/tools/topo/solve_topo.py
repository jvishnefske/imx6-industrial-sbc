"""Topological CP-SAT router (no geometry in the solve).

State of net n on cut line k: one gap (layer, interval) or one point (terminal ball / via site).
  continuity : unit flow from the U1 ball point to one U2 end-ball point through consecutive lines
  capacity   : nets in a gap <= its capacity (reduced when a neighbouring via site is used)
  planarity  : rank order of two nets on the same layer is preserved between consecutive lines
  rules      : <=V vias, vertical/45 reach between lines, monotone (by construction), no F.Cu,
               DQS/CLK pairs adjacent, optional lane-on-one-layer, DQ bit/lane swaps (bit 0 fixed)

usage: solve_topo.py model.json out.json [--vias 2] [--lane strict|relaxed] [--swaps 0|1]
                     [--fix fixed.json] [--time 600] [--workers 16] [--force-unrouted]
"""
import sys, argparse, time, math
from collections import defaultdict
from ortools.sat.python import cp_model
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

def build_and_solve(M, vias=2, lane='relaxed', swaps=False, fixed=None, tlimit=600, workers=16,
                    phases=('route', 'n3', 'moves', 'vias', 'lateral'), margin=2.0, quiet=False, force_unrouted=False,
                    disable=(), core=False, hint=None, netmax=None, fixmode='hard'):
    """vias: global per-net via limit. netmax: {net: limit} overrides. A net using more than 2 vias sets t3[net];
    the objective minimises those (3 vias only where required). Points with 'move': [refs] can only be used as
    vias if those top-side parts are moved; MV[ref] is minimised after t3."""
    lines = M['lines']; NETS = M['nets']; P = M['points']; GAPS = M['gaps']
    LAY = M['layers']; INNER = [l for l in LAY if l != 'B']
    track = M['params']['track']
    def hw(y):
        f = track['field'] if (y <= M['params']['B_LO'] or y >= M['params']['B_HI']) else track['gap']
        return f[0] / 2
    gaps_at = defaultdict(list)
    for g in GAPS:
        w2 = hw(lines[g['k']])
        g['clo'], g['chi'] = g['xa'] + w2, g['xb'] - w2
        if g['chi'] < g['clo']: g['clo'] = g['chi'] = (g['xa'] + g['xb']) / 2
        gaps_at[g['k']].append(g)
    pts_at = defaultdict(list)
    for p in P:
        if p['layers']: pts_at[p['line']].append(p)
    walls = defaultdict(list)
    for (k, l, xa, xb) in M['walls']: walls[(k, l)].append((xa, xb))

    m = cp_model.CpModel()
    SW = m.NewBoolVar('swap') if swaps else None
    roles = M['roles']
    # ---- per-net state graph ----
    S = {}           # (n, sid) -> dict(var, k, kind, l/pid, pos, lo, hi)
    by_nk = defaultdict(list)
    T = defaultdict(list)   # transitions: (n) -> list of (s_from, s_to, layer, var, cost)
    R = {n: m.NewBoolVar('r_' + n) for n in NETS}
    endvars = defaultdict(dict)
    stats = defaultdict(int)
    for n in NETS:
        sp = P[M['start'][n]]
        cand = set(M['cand_end'][n]['noswap'])
        if swaps: cand |= set(M['cand_end'][n]['swap'])
        epids = {b: M['end'][n][b] for b in cand}
        exs = [P[i]['x'] for i in epids.values()] + [sp['x']]
        wlo, whi = min(exs) - margin, max(exs) + margin
        ks = pg.bounded(sp['line'], 0, len(lines) - 1)
        ke = pg.bounded(max(P[i]['line'] for i in epids.values()), 0, len(lines) - 1)
        for k in range(ks, ke + 1):
            if k == ks:
                v = R[n]; sid = ('P', sp['id'])
                S[(n, sid)] = dict(var=v, k=k, kind='start', pid=sp['id'], pos=sp['x'], lo=sp['x'], hi=sp['x'], layers=sp['layers'])
                by_nk[(n, k)].append(sid); continue
            for g in gaps_at[k]:
                if g['chi'] < wlo or g['clo'] > whi: continue
                sid = ('G', g['id'])
                S[(n, sid)] = dict(var=m.NewBoolVar(''), k=k, kind='gap', l=g['l'], gid=g['id'],
                                   pos=(g['clo'] + g['chi']) / 2, lo=g['clo'], hi=g['chi'])
                by_nk[(n, k)].append(sid)
            for p in pts_at[k]:
                if not (wlo <= p['x'] <= whi): continue
                # pass-through: a track of this net crossing the line exactly at the point, on one layer
                for l in p['layers']:
                    if p['kind'] != 'site' and l == 'B': continue        # a ball is solid copper on B.Cu
                    if p['kind'] == 'u1ball' and n in p['nets']: continue
                    sid = ('T', p['id'], l)
                    S[(n, sid)] = dict(var=m.NewBoolVar(''), k=k, kind='pass', l=l, pid=p['id'], pos=p['x'], lo=p['x'], hi=p['x'])
                    by_nk[(n, k)].append(sid)
                if p['kind'] == 'site':
                    sid = ('P', p['id'])
                    S[(n, sid)] = dict(var=m.NewBoolVar(''), k=k, kind='site', pid=p['id'], pos=p['x'], lo=p['x'], hi=p['x'], layers=p['layers'])
                    by_nk[(n, k)].append(sid)
                elif p['kind'] == 'u2ball' and p['own'] in epids:
                    sid = ('P', p['id'])
                    S[(n, sid)] = dict(var=m.NewBoolVar(''), k=k, kind='end', pid=p['id'], pos=p['x'], lo=p['x'], hi=p['x'], layers=p['layers'])
                    by_nk[(n, k)].append(sid); endvars[n][p['own']] = S[(n, sid)]['var']
        # transitions
        for k in range(ks, ke):
            dy = lines[k + 1] - lines[k]
            for a in by_nk[(n, k)]:
                A = S[(n, a)]
                if A['kind'] == 'end': continue
                for b in by_nk[(n, k + 1)]:
                    B = S[(n, b)]
                    if B['kind'] == 'start': continue
                    dist = max(0.0, B['lo'] - A['hi'], A['lo'] - B['hi'])
                    # 45-degree reach; a track only has to touch a pad (radius ~0.175), and gap centre ranges are
                    # conservative by about one track width
                    slack = M['params'].get('reach_pt', 0.19) if (A['kind'] not in ('gap', 'pass') or B['kind'] not in ('gap', 'pass')) else M['params'].get('reach_gap', 0.08)
                    if dist > dy + slack: continue
                    la = [A['l']] if A['kind'] in ('gap', 'pass') else A['layers']
                    lb = [B['l']] if B['kind'] in ('gap', 'pass') else B['layers']
                    for l in set(la) & set(lb):
                        # walls: fixed object present on both lines must stay on the same side
                        bad = False
                        for (wa, wb) in ([] if 'walls' in disable else walls.get((k, l), [])):
                            if (A['pos'] < wa) != (B['pos'] < wb): bad = True; break
                        if bad: continue
                        v = m.NewBoolVar('')
                        T[n].append((a, b, l, v, int(round(abs(B['pos'] - A['pos']) * 100))))
                        stats['trans'] += 1
        stats['states'] += sum(len(by_nk[(n, k)]) for k in range(ks, ke + 1))
    # ---- flow conservation ----
    outs = defaultdict(list); ins = defaultdict(list)
    arr = defaultdict(list); dep = defaultdict(list)       # (n, sid, layer) -> vars
    for n in NETS:
        for (a, b, l, v, c) in T[n]:
            outs[(n, a)].append(v); ins[(n, b)].append(v)
            dep[(n, a, l)].append(v); arr[(n, b, l)].append(v)
    for (n, sid), st in S.items():
        v = st['var']
        if st['kind'] != 'end': m.Add(sum(outs[(n, sid)]) == v)
        if st['kind'] != 'start': m.Add(sum(ins[(n, sid)]) == v)
    for n in NETS:
        m.Add(sum(endvars[n].values()) == R[n])
    # end-ball exclusivity and swap gating
    ball_users = defaultdict(list)
    for n in NETS:
        for b, v in endvars[n].items():
            ball_users[b].append(v)
            if swaps:
                in_no = b in M['cand_end'][n]['noswap']; in_sw = b in M['cand_end'][n]['swap']
                if in_no and not in_sw: m.AddImplication(v, SW.Not())
                if in_sw and not in_no: m.AddImplication(v, SW)
    for b, vs in ball_users.items(): m.Add(sum(vs) <= 1)
    # ---- point usage, via counting ----
    used = defaultdict(list)            # pid -> list of vars meaning "via present on all layers here"
    nvia = defaultdict(list)
    for (n, sid), st in S.items():
        if st['kind'] == 'site':
            used[st['pid']].append(st['var']); nvia[n].append(st['var'])
            for l in LAY:   # no same-layer pass-through a via site
                if arr[(n, sid, l)] or dep[(n, sid, l)]:
                    m.Add(sum(arr[(n, sid, l)]) + sum(dep[(n, sid, l)]) <= 1)
        elif st['kind'] == 'start':
            vi = [v for l in INNER for v in dep[(n, sid, l)]]
            if vi:
                u = m.NewBoolVar(''); m.Add(sum(vi) == u); used[st['pid']].append(u); nvia[n].append(u); st['vip'] = u
        elif st['kind'] == 'end':
            vi = [v for l in INNER for v in arr[(n, sid, l)]]
            if vi:
                u = m.NewBoolVar(''); m.Add(sum(vi) == u); used[st['pid']].append(u); nvia[n].append(u); st['vip'] = u
    U = {}
    for pid, vs in used.items():
        u = m.NewBoolVar(''); m.Add(sum(vs) == u); U[pid] = u
    tuse = defaultdict(list)
    for (n, sid), st in S.items():
        if st['kind'] == 'pass': tuse[(st['pid'], st['l'])].append(st['var'])
    UT = {}
    for key, vs in tuse.items():
        u = m.NewBoolVar(''); m.Add(sum(vs) == u); UT[key] = u
        if key[0] in U: m.Add(u + U[key[0]] <= 1)       # a via blocks the point on every layer
    T3 = {}
    for n in NETS:
        lim = (netmax or {}).get(n, vias)
        m.Add(sum(nvia[n]) <= lim)
        t3 = m.NewBoolVar('t3_' + n); T3[n] = t3
        m.Add(sum(nvia[n]) <= 2 + (lim - 2) * t3) if lim > 2 else m.Add(t3 == 0)
    # parts that must be moved to free a via site / via-in-pad
    MV = {}
    for pid, u in U.items():
        for ref in (P[pid].get('move') or []):
            if ref not in MV: MV[ref] = m.NewBoolVar('mv_' + ref)
            m.AddImplication(u, MV[ref])
    # sites closer than 0.5 mm cannot both be used
    plist = [p for p in P if p['id'] in U]
    for i, p in enumerate(plist):
        for q in plist[i + 1:]:
            if 'siteexcl' not in disable and abs(p['y'] - q['y']) < 0.5 and math.hypot(p['x'] - q['x'], p['y'] - q['y']) < 0.5:
                m.Add(U[p['id']] + U[q['id']] <= 1)
    # ---- capacity ----
    in_gap = defaultdict(list)
    for (n, sid), st in S.items():
        if st['kind'] == 'gap': in_gap[st['gid']].append(st['var'])
    for g in GAPS:
        vs = in_gap.get(g['id'])
        if not vs or 'capacity' in disable: continue
        lit = {}
        for side, pid in (('L', g['lp']), ('R', g['rp'])):
            lit[(side, '0')] = None
            if pid is not None:
                lit[(side, 'v')] = U.get(pid)
                lit[(side, 't')] = UT.get((pid, g['l']))
        m.Add(sum(vs) <= g['caps']['00'])
        for combo, c in g['caps'].items():
            a, b = combo[0], combo[1]
            la, lb = lit.get(('L', a)), lit.get(('R', b))
            if (a != '0' and la is None) or (b != '0' and lb is None): continue
            enf = [x for x in (la, lb) if x is not None]
            if enf and c < g['caps']['00']: m.Add(sum(vs) <= c).OnlyEnforceIf(enf)
    # ---- alive / on-layer literals, ranks ----
    alive = {}; on = {}; rank = {}
    for (n, k), sids in by_nk.items():
        a = m.NewBoolVar(''); m.Add(sum(S[(n, s)]['var'] for s in sids) == a); alive[(n, k)] = a
        pos = sum(S[(n, s)]['var'] * int(round(S[(n, s)]['pos'] * 100)) for s in sids)
        slot = m.NewIntVar(0, 63, '')
        r = m.NewIntVar(0, 12000 * 64 + 63, ''); m.Add(r == pos * 64 + slot); rank[(n, k)] = r
        for l in LAY:
            terms = []
            for s in sids:
                st = S[(n, s)]
                if st['kind'] == 'gap':
                    if st['l'] == l: terms.append(st['var'])
                elif st['kind'] == 'site':
                    terms.append(st['var'])
                else:   # terminal ball: on B; on inner layers only when it carries a VIP
                    if l == 'B': terms.append(st['var'])
                    elif 'vip' in st: terms.append(st['vip'])
            if terms:
                o = m.NewBoolVar(''); m.Add(sum(terms) == o); on[(n, k, l)] = o
    segon = {}
    segv = defaultdict(list)
    for n in NETS:
        for (a, b, l, v, c) in T[n]: segv[(n, S[(n, a)]['k'], l)].append(v)
    for key, vs in segv.items():
        o = m.NewBoolVar(''); m.Add(sum(vs) == o); segon[key] = o
    nets_k = defaultdict(list)
    for (n, k) in alive: nets_k[k].append(n)
    span = {}
    for (n, k) in alive:
        lo, hi = span.get(n, (k, k)); span[n] = (min(lo, k), max(hi, k))
    xr = {}
    for (n, k), sids in by_nk.items():
        for s in sids:
            st = S[(n, s)]; lo, hi = xr.get(n, (1e9, -1e9)); xr[n] = (min(lo, st['lo']), max(hi, st['hi']))
    O = {}
    pairs = 0
    for k, ns in nets_k.items():
        ns = sorted(ns)
        for i, a in enumerate(ns):
            for b in ns[i + 1:]:
                if xr[a][1] < xr[b][0] - 0.3 or xr[b][1] < xr[a][0] - 0.3: continue
                o = m.NewBoolVar(''); O[(a, b, k)] = o; pairs += 1
                m.Add(rank[(a, k)] + 1 <= rank[(b, k)]).OnlyEnforceIf([alive[(a, k)], alive[(b, k)], o])
                m.Add(rank[(b, k)] + 1 <= rank[(a, k)]).OnlyEnforceIf([alive[(a, k)], alive[(b, k)], o.Not()])
    # planarity: two nets whose segments between lines k and k+1 are on the same layer keep their order
    for (a, b, k), o in O.items():
        o2 = O.get((a, b, k + 1))
        if o2 is None or 'order' in disable: continue
        for l in LAY:
            lits = [segon.get((a, k, l)), segon.get((b, k, l))]
            if any(x is None for x in lits): continue
            m.Add(o == o2).OnlyEnforceIf(lits)
    # ---- differential pairs: same layer (coupled) through the gap between the chips; nowhere may another
    #      net run between P and N on their layer. Breakouts inside the BGA fields may differ (as on the board).
    PAIRS = [('DRAM_DQS0_P', 'DRAM_DQS0_N'), ('DRAM_DQS1_P', 'DRAM_DQS1_N'), ('DRAM_CLK1_P', 'DRAM_CLK1_N')]
    blo, bhi = M['params']['B_LO'], M['params']['B_HI']
    for (pp, nn) in PAIRS:
        if pp not in R or nn not in R or 'pairs' in disable: continue
        m.Add(R[pp] == R[nn])
        kstart = max(span[pp][0], span[nn][0]) + 1; kend = min(span[pp][1], span[nn][1]) - 1
        for k in range(kstart, kend + 1):
            if blo < lines[k] and lines[k + 1] < bhi:
                for l in LAY:
                    a, b = segon.get((pp, k, l)), segon.get((nn, k, l))
                    if a is not None and b is not None: m.Add(a == b)
                    elif a is not None: m.Add(a == 0)
                    elif b is not None: m.Add(b == 0)
            for x in nets_k[k]:
                if x in (pp, nn): continue
                def oo(u, w):
                    if (u, w, k) in O: return O[(u, w, k)]
                    if (w, u, k) in O: return O[(w, u, k)].Not()
                    return None
                o1, o2 = oo(pp, x), oo(nn, x)
                if o1 is None or o2 is None: continue
                for l in LAY:
                    lits = [segon.get((pp, k, l)), segon.get((nn, k, l)), segon.get((x, k, l))]
                    if any(z is None for z in lits): continue
                    m.Add(o1 == o2).OnlyEnforceIf(lits)
    # ---- lanes ----
    lane_ok = {}
    for ln, nets in M['lanes'].items():
        members = [n for n in NETS if M['lane_of'].get(n) == int(ln)]
        c = m.NewBoolVar('lane%s' % ln)
        for n in members: m.AddImplication(c, R[n])
        m.Add(sum(R[n] for n in members) >= len(members)).OnlyEnforceIf(c)
        lane_ok[ln] = c
        if lane == 'strict':
            li = m.NewBoolVar('')
            for n in members:
                for (nk, sid), st in [((n, s), S[(n, s)]) for kk in range(span[n][0], span[n][1] + 1) for s in by_nk[(n, kk)]]:
                    if st['kind'] in ('gap', 'pass') and st['l'] == 'I1': m.AddImplication(st['var'], li)
                    if st['kind'] in ('gap', 'pass') and st['l'] == 'I4': m.AddImplication(st['var'], li.Not())
    # ---- fixed assignment (validation) ----
    assume = {}
    if fixed:
        for n, states in fixed.items():
            lit = m.NewBoolVar('fix_' + n); assume[n] = lit
            m.Add(R[n] == 1).OnlyEnforceIf(lit)
            for st_ in states:
                sid = tuple(st_)
                if (n, sid) not in S: raise KeyError('fixed state not in model: %s %s' % (n, sid))
                m.Add(S[(n, sid)]['var'] == 1).OnlyEnforceIf(lit)
        if core:
            m.AddAssumptions(list(assume.values()))
        else:
            for lit in assume.values(): m.Add(lit == 1)
        if force_unrouted:
            for n in NETS:
                if n not in fixed: m.Add(R[n] == 0)
    if hint:
        seen = set()
        for n, states in hint.items():
            if n not in R: continue
            for v in [R[n]] + [S[(n, tuple(st_))]['var'] for st_ in states if (n, tuple(st_)) in S]:
                if v.Index() in seen: continue
                seen.add(v.Index()); m.AddHint(v, 1)
    stats.update(nets=len(NETS), pairs_order=pairs, gaps=len(GAPS), points=len(P))
    proto = m.Proto()
    stats.update(cp_vars=len(proto.variables), cp_constraints=len(proto.constraints))
    # ---- lexicographic objective ----
    solver = cp_model.CpSolver(); solver.parameters.num_search_workers = workers
    routed = sum(R.values()); groups = sum(lane_ok.values())
    viasum = sum(v for n in NETS for v in nvia[n])
    lateral = sum(v * c for n in NETS for (a, b, l, v, c) in T[n])
    res = dict(stats=dict(stats), phases=[])
    t0 = time.time()
    n3 = sum(T3.values()); nmv = sum(MV.values()) if MV else 0
    objs = [('route', 10 * routed + groups, 'max'), ('n3', n3, 'min'), ('moves', nmv, 'min'),
            ('vias', viasum, 'min'), ('lateral', lateral, 'min')]
    if fixed and fixmode == 'hard': objs = [('route', 10 * routed + groups, 'max')]
    status = None
    for name, expr, sense in objs:
        if name not in phases: continue
        (m.Maximize if sense == 'max' else m.Minimize)(expr)
        solver.parameters.max_time_in_seconds = tlimit
        status = solver.Solve(m)
        st = solver.StatusName(status)
        ph = dict(phase=name, status=st, time=round(solver.WallTime(), 1))
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            val = int(round(solver.ObjectiveValue())); bnd = solver.BestObjectiveBound()
            ph.update(value=val, bound=bnd)
            if not quiet: print(name, st, 'value', val, 'bound', bnd, 't', ph['time'], flush=True)
            # keep this level and hint the solution for the next phase
            if sense == 'max': m.Add(expr >= val)
            else: m.Add(expr <= val)
            m.ClearHints()
            seen = set()
            for (n, sid), stt in S.items():
                if stt['var'].Index() in seen: continue
                seen.add(stt['var'].Index()); m.AddHint(stt['var'], solver.Value(stt['var']))
            for n in NETS:
                for (a, b, l, v, c) in T[n]: m.AddHint(v, solver.Value(v))
        else:
            if not quiet: print(name, st, flush=True)
            res['phases'].append(ph); res['status'] = st
            if core and assume:
                inv = {v.Index(): n for n, v in assume.items()}
                res['core'] = sorted(inv[i] for i in solver.SufficientAssumptionsForInfeasibility() if i in inv)
            return res
        res['phases'].append(ph)
    # ---- extract ----
    sol = {}
    for n in NETS:
        if not solver.Value(R[n]): continue
        path = []
        for k in range(span[n][0], span[n][1] + 1):
            for s in by_nk[(n, k)]:
                st = S[(n, s)]
                if solver.Value(st['var']):
                    lay = None
                    if st['kind'] in ('gap', 'pass'): lay = st['l']
                    path.append(dict(k=k, y=lines[k], kind=st['kind'], id=s[1], l=lay, pos=round(st['pos'], 4),
                                     rank=solver.Value(rank[(n, k)])))
        # layers between states from the chosen transitions
        tl = {}
        for (a, b, l, v, c) in T[n]:
            if solver.Value(v): tl[(S[(n, a)]['k'])] = l
        for st in path: st['out_layer'] = tl.get(st['k'])
        sol[n] = dict(path=path, vias=sum(solver.Value(v) for v in nvia[n]))
    moved = sorted(r for r, v in MV.items() if solver.Value(v))
    res.update(status=solver.StatusName(status), routed=len(sol), sol=sol, moved=moved,
               n3=sum(1 for x in sol.values() if x['vias'] > 2),
               swap=(solver.Value(SW) if swaps else 0),
               lanes={ln: solver.Value(c) for ln, c in lane_ok.items()}, time=round(time.time() - t0, 1))
    return res

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('model'); ap.add_argument('out')
    ap.add_argument('--vias', type=int, default=2); ap.add_argument('--lane', default='relaxed')
    ap.add_argument('--swaps', type=int, default=0); ap.add_argument('--fix'); ap.add_argument('--time', type=float, default=600)
    ap.add_argument('--workers', type=int, default=16); ap.add_argument('--force-unrouted', action='store_true')
    ap.add_argument('--phases', default='route,n3,moves,vias,lateral'); ap.add_argument('--hint')
    a = ap.parse_args()
    M = pg.read_json(a.model)
    fixed = pg.read_json(a.fix) if a.fix else None
    res = build_and_solve(M, vias=a.vias, lane=a.lane, swaps=bool(a.swaps), fixed=fixed, tlimit=a.time,
                          workers=a.workers, phases=a.phases.split(','), force_unrouted=a.force_unrouted,
                          hint=(pg.read_json(a.hint) if a.hint else None))
    pg.write_json(a.out, res)
    print('status', res.get('status'), 'routed', res.get('routed'), 'stats', res['stats'])
