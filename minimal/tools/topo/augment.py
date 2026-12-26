"""Large-neighbourhood search on the topological model.

Start from a legal base assignment (fixed paths), maximise the number of routed nets with the base
fixed, then repeatedly free a neighbourhood (the routed nets whose x-span overlaps an unrouted net)
and re-solve; accept only strict improvements. Every accepted state is a full solution of the model.
usage: augment.py model.json base_fixed.json out.json --vias N --lane strict|relaxed --swaps 0|1 --budget SEC
"""
import sys, os, argparse, time
sys.path.insert(0, os.path.dirname(__file__))
from solve_topo import build_and_solve
from blockers import as_states
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

ap = argparse.ArgumentParser(); ap.add_argument('model'); ap.add_argument('base'); ap.add_argument('out')
ap.add_argument('--vias', type=int, default=2); ap.add_argument('--lane', default='relaxed')
ap.add_argument('--swaps', type=int, default=0); ap.add_argument('--budget', type=float, default=1200)
ap.add_argument('--workers', type=int, default=6); ap.add_argument('--hood', type=int, default=10)
a = ap.parse_args()
M = pg.read_json(a.model); base = pg.read_json(a.base); P = M['points']
t0 = time.time(); log = []

def solve(fixed, tl):
    return build_and_solve(M, vias=a.vias, lane=a.lane, swaps=bool(a.swaps), fixed=fixed, tlimit=tl,
                           workers=a.workers, quiet=True, phases=('route',))
def xspan(n):
    xs = [P[M['start'][n]]['x']] + [P[i]['x'] for i in M['end'][n].values()]
    return min(xs) - 1.0, max(xs) + 1.0

best = solve(base, 300)
assert best.get('status') in ('OPTIMAL', 'FEASIBLE'), 'base infeasible: %s' % best.get('status')
log.append(dict(t=round(time.time() - t0), routed=best['routed'], step='base+free'))
print('base', len(base), '-> routed', best['routed'], flush=True)
improved = True
while improved and time.time() - t0 < a.budget:
    improved = False
    cur = as_states(best)
    for u in [n for n in M['nets'] if n not in cur]:
        if time.time() - t0 > a.budget: break
        lo, hi = xspan(u)
        near = sorted((abs((xspan(n)[0] + xspan(n)[1]) / 2 - (lo + hi) / 2), n) for n in cur
                      if xspan(n)[1] >= lo and xspan(n)[0] <= hi)
        hood = {n for _, n in near[:a.hood]}
        fixed = {n: s for n, s in cur.items() if n not in hood}
        r = solve(fixed, 180)
        ok = r.get('status') in ('OPTIMAL', 'FEASIBLE')
        log.append(dict(t=round(time.time() - t0), target=u, freed=len(hood), routed=r.get('routed') if ok else None, status=r.get('status')))
        print('  free %2d around %-14s -> %s %s' % (len(hood), u, r.get('status'), r.get('routed')), flush=True)
        if ok and r['routed'] > best['routed']:
            best = r; improved = True
            print('  improved ->', best['routed'], flush=True)
            break
best['lns_log'] = log
pg.write_json(a.out, best)
print('final routed', best['routed'], 'lanes', best.get('lanes'), 'swap', best.get('swap'), 'time', round(time.time() - t0))
