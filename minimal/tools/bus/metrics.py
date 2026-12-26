"""Regularity metrics for an explicit-geometry solution (segs per net).

  bends per net : direction changes along the merged polyline
  parallelism   : fraction of a net's gap length (GAP_Y0..GAP_Y1) that runs next to a same-layer neighbour at a
                  constant bus pitch (0.2 mm on vertical runs, 0.283 mm horizontal = 0.2 mm perpendicular on
                  45 deg runs, 0.25/0.354 mm for coupled pairs), sampled every 0.05 mm
usage: python3 metrics.py sol.json [--g0 111.2 --g1 121.2]
"""
import json, os, sys, math, argparse, collections
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

ap = argparse.ArgumentParser(); ap.add_argument('sol'); ap.add_argument('--g0', type=float, default=111.2)
ap.add_argument('--g1', type=float, default=121.2); ap.add_argument('--json')
a = ap.parse_args()
a.sol = pg.path(a.sol)
if a.json:
    a.json = pg.path(a.json)
S = pg.read_json(a.sol)
nets = S['nets']


def pts_of(p):
    segs = p['segs']
    out = []
    for l, p0, p1 in segs:
        out.append((l, tuple(p0), tuple(p1)))
    return out


def bends(segs):
    dirs = []
    for l, p0, p1 in sorted(segs, key=lambda s: min(s[1][1], s[2][1])):
        dx, dy = p1[0] - p0[0], p1[1] - p0[1]
        if abs(dx) + abs(dy) < 1e-6:
            continue
        if dy < 0:
            dx, dy = -dx, -dy
        d = (l, 0 if abs(dx) < 1e-6 else (1 if dx > 0 else -1))
        if not dirs or dirs[-1] != d:
            dirs.append(d)
    return max(0, len(dirs) - 1)


def x_at(segs, y):
    for l, p0, p1 in segs:
        lo, hi = min(p0[1], p1[1]), max(p0[1], p1[1])
        if lo - 1e-9 <= y <= hi + 1e-9 and hi - lo > 1e-9:
            t = (y - p0[1]) / (p1[1] - p0[1])
            return l, p0[0] + t * (p1[0] - p0[0]), (p1[0] - p0[0]) / (p1[1] - p0[1])
    return None, None, None


PAIR = {frozenset(('DRAM_DQS0_P', 'DRAM_DQS0_N')), frozenset(('DRAM_DQS1_P', 'DRAM_DQS1_N')),
        frozenset(('DRAM_CLK1_P', 'DRAM_CLK1_N'))}
segs = {n: pts_of(p) for n, p in nets.items()}
par = collections.Counter(); tot = collections.Counter()
y = a.g0 + 0.025
while y < a.g1:
    rows = collections.defaultdict(list)
    for n in nets:
        l, x, sl = x_at(segs[n], y)
        if l:
            rows[l].append((x, sl, n))
    for l, lst in rows.items():
        lst.sort()
        for i, (x, sl, n) in enumerate(lst):
            tot[n] += 1
            ok = False
            for j in (i - 1, i + 1):
                if 0 <= j < len(lst):
                    x2, sl2, n2 = lst[j]
                    pp = 0.25 if frozenset((n, n2)) in PAIR else 0.2
                    want = pp * (math.sqrt(2) if abs(sl) > 0.5 and abs(sl2) > 0.5 else 1.0)
                    if abs(abs(x2 - x) - want) < 0.012 and abs(sl - sl2) < 1e-3:
                        ok = True
            par[n] += ok
    y += 0.05
B = {n: bends(segs[n]) for n in nets}
P = {n: (par[n] / tot[n] if tot[n] else 0.0) for n in nets}
groups = {'lane0': [n for n in nets if any(n.endswith(s) for s in ('D0', 'D1', 'D2', 'D3', 'D4', 'D5', 'D6', 'D7', 'DQM0', 'DQS0_P', 'DQS0_N'))],
          'lane1': [n for n in nets if any(n.endswith(s) for s in ('D8', 'D9', 'D10', 'D11', 'D12', 'D13', 'D14', 'D15', 'DQM1', 'DQS1_P', 'DQS1_N'))]}
groups['addr_cmd'] = [n for n in nets if n not in groups['lane0'] + groups['lane1'] and 'RESET' not in n]
out = {}
for g, mem in groups.items():
    if not mem:
        continue
    out[g] = dict(nets=len(mem), bends_per_net=round(sum(B[n] for n in mem) / len(mem), 2),
                  parallel_frac=round(sum(P[n] for n in mem) / len(mem), 3))
out['all'] = dict(nets=len(nets), bends_per_net=round(sum(B.values()) / len(nets), 2),
                  parallel_frac=round(sum(P.values()) / len(nets), 3))
print(json.dumps(out, indent=1))
if a.json:
    pg.write_json(a.json, {'groups': out, 'bends': B, 'parallel': P}, indent=1)
