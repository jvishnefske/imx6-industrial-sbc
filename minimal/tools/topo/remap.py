"""Carry a topological solution from one model to another by geometry (gap/point ids differ between models).

usage: python3 remap.py old_model.json old_solution.json new_model.json out_states.json
Writes {net: [[kind, id(, layer)], ...]} valid in the new model (fixed/hint format). Nets that can't be mapped
on some line are reported and dropped.
"""
import sys
from collections import defaultdict
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg


def remap(MA, SA, MB):
    LA, LB = MA['lines'], MB['lines']
    kmap = {}
    for k, y in enumerate(LA):
        kb = min(range(len(LB)), key=lambda j: abs(LB[j] - y))
        if abs(LB[kb] - y) < 1e-3: kmap[k] = kb
    gB = defaultdict(list)
    for g in MB['gaps']: gB[(g['k'], g['l'])].append(g)
    pB = {(round(p['x'], 3), round(p['y'], 3)): p for p in MB['points']}
    PA = MA['points']; GA = {g['id']: g for g in MA['gaps']}
    out, bad = {}, {}
    for n, s in SA['sol'].items():
        st = []
        for p in s['path']:
            k = kmap.get(p['k'])
            if k is None: bad[n] = 'line %d' % p['k']; break
            if p['kind'] == 'gap':
                g = GA[p['id']]
                x = p['pos']
                cands = [h for h in gB[(k, g['l'])] if h['xa'] - 1e-6 <= x <= h['xb'] + 1e-6]
                if not cands:
                    cands = sorted(gB[(k, g['l'])], key=lambda h: min(abs(h['xa'] - x), abs(h['xb'] - x)))[:1]
                if not cands: bad[n] = 'gap k%d' % k; break
                st.append(['G', cands[0]['id']])
            else:
                q = PA[p['id']]
                qb = pB.get((round(q['x'], 3), round(q['y'], 3)))
                if qb is None: bad[n] = 'point (%.3f,%.3f)' % (q['x'], q['y']); break
                st.append(['T', qb['id'], p['l']] if p['kind'] == 'pass' else ['P', qb['id']])
        else:
            out[n] = st
    return out, bad


if __name__ == '__main__':
    MA, SA, MB = (pg.read_json(f) for f in sys.argv[1:4])
    out, bad = remap(MA, SA, MB)
    pg.write_json(sys.argv[4], out)
    print('mapped', len(out), 'dropped', bad)
