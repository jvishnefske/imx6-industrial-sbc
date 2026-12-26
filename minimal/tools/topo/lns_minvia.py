"""LNS for the minimum-via topology: keep every net routed, then use 3 vias only where required.

Starting from a full solution (states, e.g. from remap.py), repeatedly free a neighbourhood around one
3-via net and re-solve with that net limited to 2 vias and the objective
  routed (max) > nets with 3 vias (min) > parts moved (min) > total vias (min) > lateral (min).
A move is accepted only if it is lexicographically better. A final straightening sweep frees windows of
nets and minimises lateral travel with everything above it held.
usage: lns_minvia.py model.json base_states.json out.json [--budget 3600] [--hood 10] [--workers 8]
"""
import sys, os, argparse, time
sys.path.insert(0, os.path.dirname(__file__))
from solve_topo import build_and_solve
from blockers import as_states
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

ap = argparse.ArgumentParser(); ap.add_argument('model'); ap.add_argument('base'); ap.add_argument('out')
ap.add_argument('--budget', type=float, default=3600); ap.add_argument('--hood', type=int, default=10)
ap.add_argument('--workers', type=int, default=8); ap.add_argument('--lane', default='relaxed')
ap.add_argument('--swaps', type=int, default=1); ap.add_argument('--straighten', type=float, default=900)
a = ap.parse_args()
M = pg.read_json(a.model); base = pg.read_json(a.base); P = M['points']
t0 = time.time(); log = []


def key(r):
    """lexicographic score (bigger is better)"""
    lat = r.get('lateral', 0)
    return (r['routed'], -r['n3'], -len(r['moved']), -r['nvias'], -lat)


def score(r):
    r['nvias'] = sum(s['vias'] for s in r['sol'].values())
    r['lateral'] = sum(abs(p2['pos'] - p1['pos']) for s in r['sol'].values()
                       for p1, p2 in zip(s['path'], s['path'][1:]))
    return r


def solve(fixed, hint, tl, netmax=None, phases=('route', 'n3', 'moves', 'vias', 'lateral')):
    r = build_and_solve(M, vias=3, lane=a.lane, swaps=bool(a.swaps), fixed=fixed, tlimit=tl, workers=a.workers,
                        quiet=True, phases=phases, hint=hint, netmax=netmax, fixmode='soft', margin=2.6)
    if r.get('status') not in ('OPTIMAL', 'FEASIBLE') or 'sol' not in r: return None
    return score(r)


def xmid(n):
    xs = [P[M['start'][n]]['x']] + [P[i]['x'] for i in M['end'][n].values()]
    return (min(xs) + max(xs)) / 2


# base repair: nets whose seed path breaks this model's rules are unfixed (CP-SAT assumption core) and re-routed
for rep in range(20):
    r0 = build_and_solve(M, vias=3, lane=a.lane, swaps=bool(a.swaps), fixed=base, tlimit=300, workers=a.workers,
                         quiet=True, phases=('route',), core=True, margin=2.6)
    if r0.get('status') in ('OPTIMAL', 'FEASIBLE'): break
    core = r0.get('core') or []
    if not core: raise SystemExit('base infeasible and no core: %s' % r0.get('status'))
    drop = core[:max(1, len(core) // 2)] if len(core) > 4 else core
    print('base repair %d: core %d nets, unfixing %s' % (rep, len(core), drop), flush=True)
    for n in drop: base.pop(n, None)
best = solve(base, base, 300)
assert best is not None, 'base infeasible in this model'
print('base: routed %d n3 %d moved %d vias %d' % (best['routed'], best['n3'], len(best['moved']), best['nvias']), flush=True)
log.append(dict(t=round(time.time() - t0), step='base', routed=best['routed'], n3=best['n3'], moved=best['moved']))

# phase A: remove 3-via nets one neighbourhood at a time
tried = set()
while time.time() - t0 < a.budget:
    cur = as_states(best)
    unr = sorted((n for n in M['nets'] if n not in best['sol'] and n not in tried), key=xmid)
    three = sorted((n for n, s in best['sol'].items() if s['vias'] > 2 and n not in tried), key=xmid)
    if not unr and not three: break
    u = (unr or three)[0]; tried.add(u)
    lim = None if u in unr else {u: 2}
    for hood in (a.hood, 2 * a.hood):
        near = sorted(cur, key=lambda n: abs(xmid(n) - xmid(u)))[:hood + 1]
        fixed = {n: s for n, s in cur.items() if n not in near}
        r = solve(fixed, cur, 240, netmax=lim)
        ok = r is not None and key(r) > key(best)
        log.append(dict(t=round(time.time() - t0), target=u, hood=hood, ok=ok,
                        routed=r and r['routed'], n3=r and r['n3'], moved=r and r['moved']))
        print('  %-14s hood %2d -> %s' % (u, hood, ('routed %d n3 %d moved %s' % (r['routed'], r['n3'], r['moved'])) if r else 'no solution'), flush=True)
        if ok:
            best = r; tried.discard(u); break
    if best['n3'] == 0 and best['routed'] == len(M['nets']): break

# phase B: straightening sweep (windows of nets by x), lateral only, all else held at best
t1 = time.time()
nets = sorted(best['sol'], key=xmid)
win = max(6, a.hood)
i = 0
while time.time() - t1 < a.straighten and i < len(nets):
    cur = as_states(best)
    hood = set(nets[i:i + win])
    fixed = {n: s for n, s in cur.items() if n not in hood}
    nm = {n: (3 if best['sol'][n]['vias'] > 2 else 2) for n in hood}     # never add a 3rd via while straightening
    r = solve(fixed, cur, 120, netmax=nm)
    ok = r is not None and key(r) > key(best)
    print('  straighten %2d..%2d -> %s lateral %.1f' % (i, i + win, 'ok' if ok else 'keep', r['lateral'] if r else -1), flush=True)
    if ok: best = r
    i += win // 2
best['lns_log'] = log
pg.write_json(a.out, best)
print('final routed %d n3 %d moved %s vias %d lateral %.1f time %d' % (best['routed'], best['n3'], best['moved'], best['nvias'],
      best['lateral'], time.time() - t0))
