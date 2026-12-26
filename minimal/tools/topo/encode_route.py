"""Encode an existing routed board (geo.json) as fixed topological states for model validation.

usage: python3 encode_route.py geo.json model.json fixed.json [net ...]
Writes {net: [[kind, id], ...]} for every DDR net that is routed U1->U2, and prints any line where
the routed geometry has no matching gap/point in the model (= the model is too conservative there).
"""
import sys, math
from collections import defaultdict
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
G = pg.read_json(sys.argv[1]); M = pg.read_json(sys.argv[2]); OUT = sys.argv[3]
only = set(sys.argv[4:])
lines = M['lines']; P = M['points']
gaps_at = defaultdict(list)
for g in M['gaps']: gaps_at[(g['k'], g['l'])].append(g)
pt_at = {}
pts_line = defaultdict(list)
for p in P: pts_line[p['line']].append(p)
for p in P: pt_at[(round(p['x'], 2), round(p['y'], 2))] = p
trk = defaultdict(list); vias = defaultdict(list)
for t in G['tracks']:
    if t['l'] in ('B', 'I1', 'I4'): trk[t['net']].append(t)
for v in G['vias']: vias[v['net']].append(v)

def crossings(n, y):
    out = set()
    for t in trk[n]:
        y1, y2 = t['y1'], t['y2']
        if abs(y1 - y2) < 1e-6: continue
        lo, hi = min(y1, y2), max(y1, y2)
        if lo - 1e-6 <= y <= hi + 1e-6:
            x = t['x1'] + (t['x2'] - t['x1']) * (y - y1) / (y2 - y1)
            out.add((t['l'], round(x, 3)))
    return out

fixed, problems = {}, []
for n in M['nets']:
    if only and n not in only: continue
    sp = P[M['start'][n]]
    endb = M['cand_end'][n]['noswap']
    own = [b for b in endb if b in M['end'][n]]
    ep = None
    for b in endb:
        pid = M['end'][n][b]
        if abs(P[pid]['x'] - [q for q in P if q['id'] == pid][0]['x']) < 1e-9: pass
    # current mapping: the U2 ball the net is connected to on the board
    u2 = [p for p in G['pads'] if p['ref'] == 'U2' and p['net'] == n]
    if not u2: continue
    ep = P[M['end'][n][u2[0]['num']]]
    if not trk[n]: continue
    states, bad = [], []
    k0 = pg.bounded(sp['line'], 0, len(lines) - 1)
    for k in range(k0, pg.bounded(ep['line'], 0, len(lines) - 1) + 1):
        y = lines[k]
        if k == k0: states.append(['P', sp['id']]); continue
        if k == ep['line']: states.append(['P', ep['id']]); continue
        vv = [v for v in vias[n] if abs(v['y'] - y) < 0.02]
        if vv:
            v = vv[0]; p = pt_at.get((round(v['x'], 2), round(v['y'], 2)))
            if p is None or not p['layers']: bad.append('k%d y%.2f via (%.3f,%.3f) not a usable site' % (k, y, v['x'], v['y'])); continue
            states.append(['P', p['id']]); continue
        cs = crossings(n, y)
        if len(cs) != 1:
            bad.append('k%d y%.2f crossings %s' % (k, y, sorted(cs))); continue
        (l, x), = cs
        pp = [q for q in pts_line[k] if l in q['layers'] and abs(q['x'] - x) < 0.03 and not (q['kind'] != 'site' and l == 'B')]
        if pp:
            states.append(['T', pp[0]['id'], l]); continue
        inside = [g for g in gaps_at[(k, l)] if g['xa'] - 1e-6 <= x <= g['xb'] + 1e-6]
        cands = inside or [g for g in gaps_at[(k, l)] if g['xa'] - 0.05 <= x <= g['xb'] + 0.05]
        if not cands: bad.append('k%d y%.2f %s x=%.3f in no gap' % (k, y, l, x)); continue
        g = min(cands, key=lambda g: abs((g['xa'] + g['xb']) / 2 - x))
        states.append(['G', g['id']])
    if bad:
        problems.append((n, bad))
    else:
        fixed[n] = states
pg.write_json(OUT, fixed)
print('encoded', len(fixed), 'nets; problems in', len(problems))
for n, b in problems:
    print(' ', n, '; '.join(b[:4]), ('... +%d' % (len(b) - 4)) if len(b) > 4 else '')
