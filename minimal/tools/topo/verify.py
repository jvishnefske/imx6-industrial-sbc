"""Independent check of a topological solution against the model (does not use the CP-SAT model).
usage: verify.py model.json solution.json [--vias 2] [--lane strict]"""
import sys, argparse
from collections import defaultdict
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
ap = argparse.ArgumentParser(); ap.add_argument('model'); ap.add_argument('sol'); ap.add_argument('--vias', type=int, default=2)
ap.add_argument('--lane', default='relaxed'); a = ap.parse_args()
M = pg.read_json(a.model); S = pg.read_json(a.sol); L = M['lines']; P = M['points']; G = {g['id']: g for g in M['gaps']}
tr = M['params']['track']
def hw(y): return (tr['field'] if (y <= M['params']['B_LO'] or y >= M['params']['B_HI']) else tr['gap'])[0] / 2
err = []
def rng(p):
    if p['kind'] == 'gap':
        g = G[p['id']]; w = hw(L[g['k']]); lo, hi = g['xa'] + w, g['xb'] - w
        return (min(lo, hi), max(lo, hi)) if hi >= lo else ((g['xa'] + g['xb']) / 2,) * 2
    return (P[p['id']]['x'],) * 2
viause = defaultdict(int); tuse = defaultdict(int); load = defaultdict(int)
for n, s in S['sol'].items():
    pth = s['path']
    if pth[0]['kind'] != 'start' or pth[0]['id'] != M['start'][n]: err.append((n, 'bad start'))
    if pth[-1]['kind'] != 'end' or P[pth[-1]['id']]['own'] not in M['end'][n]: err.append((n, 'bad end'))
    for i, p in enumerate(pth):
        if i and p['k'] != pth[i - 1]['k'] + 1: err.append((n, 'line skip at', p['k']))
    nv = 0
    for i in range(len(pth) - 1):
        A, B = pth[i], pth[i + 1]; l = A['out_layer']; dy = L[B['k']] - L[A['k']]
        la, lb = rng(A), rng(B); dist = max(0, lb[0] - la[1], la[0] - lb[1])
        slack = M['params'].get('reach_pt', 0.19) if (A['kind'] not in ('gap', 'pass') or B['kind'] not in ('gap', 'pass')) else M['params'].get('reach_gap', 0.08)
        if dist > dy + slack + 1e-6: err.append((n, 'reach', A['k'], round(dist, 3), round(dy, 3)))
        for st in (A, B):
            if st['kind'] in ('gap', 'pass') and st['l'] != l: err.append((n, 'layer mismatch', st['k']))
        if l == 'B' and not (L[A['k']] <= M['params']['B_LO'] + 1e-6 or L[B['k']] >= M['params']['B_HI'] - 1e-6):
            err.append((n, 'B.Cu in gap region', A['k']))
    for i, p in enumerate(pth):
        if p['kind'] == 'site':
            lin, lout = pth[i - 1]['out_layer'], p['out_layer']
            if lin == lout: err.append((n, 'via without layer change', p['k']))
            nv += 1; viause[p['id']] += 1
        if p['kind'] == 'start' and p['out_layer'] != 'B': nv += 1; viause[p['id']] += 1
        if p['kind'] == 'end' and pth[i - 1]['out_layer'] != 'B': nv += 1; viause[p['id']] += 1
        if p['kind'] == 'pass': tuse[(p['id'], p['l'])] += 1
        if p['kind'] == 'gap': load[p['id']] += 1
    if nv > a.vias: err.append((n, 'vias', nv))
    if nv != s['vias']: err.append((n, 'via count mismatch', nv, s['vias']))
for pid, c in viause.items():
    if c > 1: err.append(('point', pid, 'used by %d vias' % c))
for (pid, l), c in tuse.items():
    if c > 1 or viause.get(pid): err.append(('point', pid, l, 'pass-through conflict'))
for gid, c in load.items():
    g = G[gid]
    def st(pid):
        if pid is None: return '0'
        if viause.get(pid): return 'v'
        if tuse.get((pid, g['l'])): return 't'
        return '0'
    capv = g['caps'][st(g['lp']) + st(g['rp'])]
    if c > capv: err.append(('gap', gid, L[g['k']], g['l'], 'load %d > cap %d' % (c, capv)))
# planarity: on each strip, nets on the same layer keep their left-to-right order (positions; ties by rank)
at = defaultdict(dict)
for n, s in S['sol'].items():
    for p in s['path']: at[p['k']][n] = p
ncross = 0
for k in sorted(at):
    if k + 1 not in at: continue
    ns = [n for n in at[k] if n in at[k + 1] and at[k][n]['out_layer']]
    for i, x in enumerate(ns):
        for y in ns[i + 1:]:
            if at[k][x]['out_layer'] != at[k][y]['out_layer']: continue
            def key(p): return (p['pos'], p['rank'])
            s0 = key(at[k][x]) < key(at[k][y]); s1 = key(at[k + 1][x]) < key(at[k + 1][y])
            if s0 != s1: ncross += 1; err.append(('cross', x, y, at[k][x]['out_layer'], L[k]))
# lanes
if a.lane == 'strict':
    for ln in ('0', '1'):
        lays = set()
        for n, s in S['sol'].items():
            if M['lane_of'].get(n) == int(ln):
                lays |= {p['l'] for p in s['path'] if p['kind'] in ('gap', 'pass') and p['l'] in ('I1', 'I4')}
        if len(lays) > 1: err.append(('lane', ln, sorted(lays)))
# swaps used
swaps = {n: P[s['path'][-1]['id']]['own'] for n, s in S['sol'].items() if P[s['path'][-1]['id']]['own'] != M['cand_end'][n]['noswap'][0]
         and len(M['cand_end'][n]['noswap']) == 1}
bitswaps = {n: P[s['path'][-1]['id']]['own'] for n, s in S['sol'].items()
            if len(M['cand_end'][n]['noswap']) > 1}
print('nets', len(S['sol']), 'errors', len(err), 'crossings', ncross)
for e in err[:30]: print(' ', e)
print('vias per net', dict(sorted(defaultdict(int, {v: sum(1 for s in S['sol'].values() if s['vias'] == v) for v in range(5)}).items())))
pg.write_json(a.sol.replace('.json', '_verify.json'),
              {'errors': err, 'end_balls': {n: P[s['path'][-1]['id']]['own'] for n, s in S['sol'].items()}}, indent=1)
