"""Hybrid: keep an existing routed set fixed (e.g. the committed board, encoded with encode_route.py) and solve
only the remaining nets, with the min-via objective (routed > nets with 3 vias > parts moved > vias > lateral).
usage: hybrid_solve.py model.json fixed_states.json out.json [--time 300] [--vias 3]"""
import sys, os, argparse
sys.path.insert(0, os.path.dirname(__file__))
from solve_topo import build_and_solve
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
ap = argparse.ArgumentParser(); ap.add_argument('model'); ap.add_argument('fixed'); ap.add_argument('out')
ap.add_argument('--time', type=float, default=300); ap.add_argument('--vias', type=int, default=3); ap.add_argument('--workers', type=int, default=16)
a = ap.parse_args()
M = pg.read_json(a.model); F = pg.read_json(a.fixed)
r = build_and_solve(M, vias=a.vias, lane='relaxed', swaps=False, fixed=F, tlimit=a.time, workers=a.workers,
                    phases=('route', 'n3', 'moves', 'vias', 'lateral'), hint=F, fixmode='soft', margin=2.6)
pg.write_json(a.out, r)
new = sorted(set(r.get('sol', {})) - set(F))
print('status', r.get('status'), 'routed', r.get('routed'), 'new', new, 'n3', r.get('n3'),
      '3-via nets', sorted(n for n, s in r.get('sol', {}).items() if s['vias'] > 2), 'moved', r.get('moved'))
