"""Benchmark: CP-SAT time vs model size on nested random subsets of the DDR nets (from scratch, route phase).
usage: bench.py model.json out.json [--sizes 2,4,...] [--limit 180] [--workers 8] [--seed 1] [--reps 1]"""
import sys, os, random, argparse, time
sys.path.insert(0, os.path.dirname(__file__))
from solve_topo import build_and_solve
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

ap = argparse.ArgumentParser(); ap.add_argument('model'); ap.add_argument('out')
ap.add_argument('--sizes', default='2,4,6,8,10,12,16,20,24,30,40,50'); ap.add_argument('--limit', type=float, default=180)
ap.add_argument('--workers', type=int, default=8); ap.add_argument('--seed', type=int, default=1); ap.add_argument('--reps', type=int, default=1)
a = ap.parse_args()
M0 = pg.read_json(a.model)
PAIRS = [('DRAM_DQS0_P', 'DRAM_DQS0_N'), ('DRAM_DQS1_P', 'DRAM_DQS1_N'), ('DRAM_CLK1_P', 'DRAM_CLK1_N')]
rows = []
for rep in range(a.reps):
    rnd = random.Random(a.seed + rep)
    order = list(M0['nets']); rnd.shuffle(order)
    # keep pair partners adjacent in the order so subsets contain whole pairs
    seq = []
    for n in order:
        if n in seq: continue
        seq.append(n)
        for p, q in PAIRS:
            if n == p and q not in seq: seq.append(q)
            if n == q and p not in seq: seq.append(p)
    for k in [int(x) for x in a.sizes.split(',')]:
        sub = seq[:k]
        M = dict(M0); M['nets'] = sub
        t0 = time.time()
        r = build_and_solve(M, vias=3, lane='relaxed', swaps=False, tlimit=a.limit, workers=a.workers,
                            quiet=True, phases=('route',))
        ph = r['phases'][0] if r.get('phases') else {}
        row = dict(rep=rep, nets=k, status=ph.get('status', r.get('status')), solve_s=ph.get('time'),
                   wall_s=round(time.time() - t0, 1), routed=r.get('routed'), value=ph.get('value'), bound=ph.get('bound'),
                   **{x: r['stats'].get(x) for x in ('cp_vars', 'cp_constraints', 'trans', 'states', 'pairs_order')})
        rows.append(row); print(row, flush=True)
        pg.write_json(a.out, rows, indent=1)
