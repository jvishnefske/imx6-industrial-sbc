"""Re-seed a (finer) model from realized LP positions: each gap state goes to the cell of the new model that
contains the net's actual x on that line; point states map by coordinates. Nets whose mapped path breaks the
new model's reach/capacity rules are left out (the LNS re-routes them).
usage: python3 remap_x.py old_model.json dumpx.json new_model.json out_states.json"""
import sys
from collections import defaultdict
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
MA, DX, MB = (pg.read_json(f) for f in sys.argv[1:4])
LA, LB = MA['lines'], MB['lines']; PA = MA['points']; PB = MB['points']; GB = {g['id']: g for g in MB['gaps']}
kmap = {k: min(range(len(LB)), key=lambda j: abs(LB[j] - y)) for k, y in enumerate(LA)}
gB = defaultdict(list)
for g in MB['gaps']: gB[(g['k'], g['l'])].append(g)
pB = {(round(p['x'], 3), round(p['y'], 3)): p for p in PB}
tr = MB['params']['track']; rp, rg = MB['params']['reach_pt'], MB['params']['reach_gap']
def hw(y): return (tr['field'] if (y <= MB['params']['B_LO'] or y >= MB['params']['B_HI']) else tr['gap'])[0] / 2
def rng(st):
    if st[0] == 'G':
        g = GB[st[1]]; w = hw(LB[g['k']]); lo, hi = g['xa'] + w, g['xb'] - w
        return (lo, hi) if hi >= lo else ((g['xa'] + g['xb']) / 2,) * 2
    return (PB[st[1]]['x'],) * 2
def line(st): return GB[st[1]]['k'] if st[0] == 'G' else PB[st[1]]['line']
out, bad = {}, {}
for n, sts in DX.items():
    res = []
    for s in sts:
        k = kmap[s['k']]
        if s['kind'] == 'gap':
            c = [g for g in gB[(k, s['l'])] if g['xa'] - 1e-6 <= s['x'] <= g['xb'] + 1e-6]
            if not c: bad[n] = 'no cell'; break
            res.append(['G', c[0]['id']])
        else:
            q = PA[s['id']]; qb = pB.get((round(q['x'], 3), round(q['y'], 3)))
            if qb is None: bad[n] = 'point'; break
            res.append(['T', qb['id'], s['l']] if s['kind'] == 'pass' else ['P', qb['id']])
    else:
        for a, b in zip(res, res[1:]):
            la, lb = rng(a), rng(b); dy = LB[line(b)] - LB[line(a)]
            d = max(0, lb[0] - la[1], la[0] - lb[1]); sl = rg if a[0] in 'GT' and b[0] in 'GT' else rp
            if d > dy + sl + 1e-6: bad[n] = 'reach'; break
        else:
            out[n] = res
load = defaultdict(list)
for n, sts in out.items():
    for st in sts:
        if st[0] == 'G': load[st[1]].append(n)
for gid, ns in load.items():
    if len(ns) > GB[gid]['cap00']:
        for n in ns: bad[n] = 'cap'; out.pop(n, None)
pg.write_json(sys.argv[4], out)
print('seeded', len(out), 'left out', len(bad), dict(sorted(bad.items())))
