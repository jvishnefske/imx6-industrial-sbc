"""Explain why each unrouted net of a solution cannot be added.

For every unrouted net: fix all routed nets to their solved states, force the net routed, and
  1) re-solve with gap capacity switched off -> if that works, report the gaps it would overfill;
  2) else with order/pairs switched off       -> report the nets it would have to cross (same layer);
  3) else                                     -> no legal path at all (reach / walls / via budget / sites).
usage: blockers.py model.json solution.json out.json [--vias N] [--lane strict|relaxed] [--swaps 0|1]
"""
import sys, argparse, os
from collections import defaultdict
sys.path.insert(0, os.path.dirname(__file__))
from solve_topo import build_and_solve
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

def as_states(sol):
    F = {}
    for n, s in sol['sol'].items():
        st = []
        for p in s['path']:
            if p['kind'] == 'gap': st.append(['G', p['id']])
            elif p['kind'] == 'pass': st.append(['T', p['id'], p['l']])
            else: st.append(['P', p['id']])
        F[n] = st
    return F

def gap_load(M, sols):
    load = defaultdict(list)
    for n, s in sols.items():
        for p in s['path']:
            if p['kind'] == 'gap': load[p['id']].append(n)
    return load

if __name__ == '__main__':
    ap = argparse.ArgumentParser(); ap.add_argument('model'); ap.add_argument('sol'); ap.add_argument('out')
    ap.add_argument('--vias', type=int, default=2); ap.add_argument('--lane', default='relaxed'); ap.add_argument('--swaps', type=int, default=0)
    a = ap.parse_args()
    M = pg.read_json(a.model); S0 = pg.read_json(a.sol)
    G = {g['id']: g for g in M['gaps']}; L = M['lines']
    F = as_states(S0)
    out = {}
    for n in M['nets']:
        if n in F: continue
        fx = dict(F); fx[n] = []
        rep = None
        r = build_and_solve(M, vias=a.vias, lane=a.lane, swaps=bool(a.swaps), fixed=fx, tlimit=120, workers=8,
                            quiet=True, phases=('route',), disable=('capacity',))
        if r.get('status') in ('OPTIMAL', 'FEASIBLE'):
            load = gap_load(M, r['sol'])
            over = []
            for p in r['sol'][n]['path']:
                if p['kind'] != 'gap': continue
                g = G[p['id']]
                if len(load[g['id']]) > g['cap00']:
                    over.append(dict(y=L[g['k']], layer=g['l'], x=[g['xa'], g['xb']], cap=g['cap00'],
                                     nets=sorted(load[g['id']])))
            rep = dict(kind='capacity', gaps=over)
        else:
            r = build_and_solve(M, vias=a.vias, lane=a.lane, swaps=bool(a.swaps), fixed=fx, tlimit=120, workers=8,
                                quiet=True, phases=('route',), disable=('capacity', 'order', 'pairs'))
            if r.get('status') in ('OPTIMAL', 'FEASIBLE'):
                # nets whose left/right relation to n flips between consecutive lines on the same segment layer
                pos = {m_: {p['k']: (p['pos'], p.get('out_layer')) for p in s['path']} for m_, s in r['sol'].items()}
                cross = set()
                for k, (x, l) in pos[n].items():
                    if k + 1 not in pos[n] or l is None: continue
                    for m_, pm in pos.items():
                        if m_ == n or k not in pm or k + 1 not in pm or pm[k][1] != l: continue
                        a0 = x - pm[k][0]; a1 = pos[n][k + 1][0] - pm[k + 1][0]
                        if a0 * a1 < 0: cross.add((m_, l, round(L[k], 2)))
                byn = defaultdict(list)
                for (m_, l, y) in cross: byn[m_].append((l, y))
                rep = dict(kind='order', crosses={m_: sorted(v)[0] for m_, v in byn.items()})
            else:
                rep = dict(kind='no-path', note='no route within reach/walls/via budget/sites even ignoring other nets\' order and capacity')
        out[n] = rep
        print(n, rep['kind'], (rep.get('gaps') or rep.get('crosses') or rep.get('note')), flush=True)
    pg.write_json(a.out, out, indent=1)
