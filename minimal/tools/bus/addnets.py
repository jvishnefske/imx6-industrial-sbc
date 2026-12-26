"""Greedy concession router: add nets one at a time against a lattice whose other DDR copper is fixed (FREE_NETS
lattice), with per-net concessions (B.Cu gap hops, <=4 vias, relaxed escape, wide window). Keeps a net only if the
joint model of all accepted nets stays feasible.

usage: python3 addnets.py lat.json hint.json out.json NET1,NET2,... [--time 120] [--orders K]
"""
import os, subprocess, sys, argparse, itertools, random
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
ap = argparse.ArgumentParser()
ap.add_argument('lat'); ap.add_argument('hint'); ap.add_argument('out'); ap.add_argument('nets')
ap.add_argument('--time', default='120'); ap.add_argument('--orders', type=int, default=6); ap.add_argument('--workers', default='8')
ap.add_argument('--win', default='50')
ap.add_argument('--base', default='', help='nets always included, without concessions (e.g. a diff pair)')
a = ap.parse_args()
here = os.path.dirname(os.path.abspath(__file__)); PY = pg.executable(os.path.join(here, '..', 'sat', 'py_sat.sh'))
LAT, HINT, OUT = pg.path(a.lat), pg.path(a.hint), pg.path(a.out)
TIME, WIN, WORKERS = pg.word(a.time), pg.word(a.win), pg.word(a.workers)
nets = pg.word(a.nets).split(',')
BASE = [x for x in pg.word(a.base).split(',') if x]
def solve(S, out):
    L = ','.join(S)
    tmp = pg.path(out + '.try')                  # never clobber the last accepted solution
    cmd = [PY, os.path.join(here, 'solve_lat.py'), LAT, tmp, '--nets', ','.join(BASE + S), '--gapB', L, '--midvia',
           '--maxvia', ','.join(f'{n}:4' for n in S), '--relax-escape', L, '--win', WIN, '--hint', HINT,
           '--feas', '--time', TIME, '--workers', WORKERS]
    if os.path.exists(tmp): os.remove(tmp)
    r = subprocess.run(cmd, capture_output=True, text=True)
    st = [l for l in r.stderr.splitlines() if l.startswith('status')]
    if os.path.exists(tmp): os.replace(tmp, out); return True, (st[-1] if st else '?')
    return False, (st[-1] if st else '?')
random.seed(1)
orders = [nets] + [random.sample(nets, len(nets)) for _ in range(a.orders - 1)]
best = []
for k, order in enumerate(orders):
    acc = []
    for n in order:
        ok, st = solve(acc + [n], OUT + f'.o{k}.json')
        if ok: acc.append(n)
        print(f'order {k} +{n}: {"OK" if ok else "no"} {st}', flush=True)
    print(f'order {k}: {len(acc)} {acc}', flush=True)
    if len(acc) > len(best):
        best = acc; ok, st = solve(acc, OUT)
    if len(best) == len(nets): break
print('BEST', len(best), best)
