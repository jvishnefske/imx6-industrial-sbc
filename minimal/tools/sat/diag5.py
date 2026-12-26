"""Why is each unrouted net unrouted?  usage: python3 diag5.py sol.json opts.json pitch cv
For every candidate (U1 opt, U2 opt) of an unrouted net: which routed nets' chosen options conflict geometrically,
and which routed nets on that layer would be order-crossed in the gap. Report the candidate with the fewest blockers."""
import sys, collections
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg
SOL = pg.read_json(sys.argv[1]); D = pg.read_json(sys.argv[2]); P = float(sys.argv[3]); CV = float(sys.argv[4])
OPTS, CONF = D['opts'], D['conf']; YA, YB = D['YA'], D['YB']; H = YB - YA
NI = pg.read_json('nets.json')
GAPV = [(104.6, 112.3), (98.9, 113.3), (107.0, 116.4), (100.4, 118.5), (107.4, 119.0)]
conf = collections.defaultdict(set)
for a, b in CONF: conf[a].add(b); conf[b].add(a)
chosen = {OPTS[k]['net']: [] for k in SOL['sel']}
for k in SOL['sel']: chosen[OPTS[k]['net']].append(k)
owner = {k: OPTS[k]['net'] for k in SOL['sel']}
by = collections.defaultdict(list)
for k, o in enumerate(OPTS):
    x1, x2 = NI[o['net']]['U1'][1], NI[o['net']]['U2'][1]
    xs = [v for s in o['segs'] for v in (s[1], s[3])] + [v[0] for v in o['vias']]
    if min(xs) < min(x1, x2) - 2.0 - 1e-6 or max(xs) > max(x1, x2) + 2.0 + 1e-6: continue
    by[(o['net'], o['side'])].append(k)
sh = lambda n: n.replace('DRAM_', '')
for n in NI:
    if n in SOL['routed']: continue
    best = None
    u1, u2 = by[(n, 'U1')], by[(n, 'U2')]
    for k1 in u1:
        g1 = {owner[c] for c in conf[k1] if c in owner}
        for k2 in u2:
            o1, o2 = OPTS[k1], OPTS[k2]
            if o1['layer'] != o2['layer'] or abs(o1['xA'] - o2['xB']) > H - 0.2: continue
            geo = g1 | {owner[c] for c in conf[k2] if c in owner}
            l = o1['layer']; xa, xb = o1['xA'], o2['xB']
            order = set()
            for m in SOL['routed']:
                if SOL['layer'][m] != l: continue
                ma, mb = SOL['XA'][m], SOL['XB'][m]
                if (xa - ma) * (xb - mb) <= 0 or abs(xa - ma) < P - 1e-6 or abs(xb - mb) < P - 1e-6: order.add(m)
            gapv = 0
            for ox, oy in GAPV:
                dA, dB = oy - YA, YB - oy
                west = xa <= ox - CV + dA and xb <= ox - CV + dB
                east = xa >= ox + CV - dA and xb >= ox + CV - dB
                if not (west or east): gapv += 1
            cost = len(geo | order) + 2 * gapv
            if best is None or cost < best[0]: best = (cost, l, xa, xb, sorted(geo), sorted(order - geo), gapv)
    if best is None:
        print(f'{sh(n):8s} no same-layer option pair within reach (U1 opts {len(u1)}, U2 opts {len(u2)})')
    else:
        c, l, xa, xb, geo, order, gv = best
        print(f'{sh(n):8s} best on {l} xA={xa} xB={xb}: geometric blockers {[sh(x) for x in geo]}; '
              f'order-crossed {[sh(x) for x in order]}; gap-via straddles {gv}')
