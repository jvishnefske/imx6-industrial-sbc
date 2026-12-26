"""Channel usage of a solution + rules needed to realise it.
usage: python3 chan.py sol.json opts.json [gap.json]
For every pair of neighbouring obstacles on a layer (inner: vias; B.Cu: BGA lands, VIP lands share the land)
count the other-net tracks that pass between them (cross the centre-centre line), then classify the rules
needed for that many tracks at that centre spacing."""
import math, sys, collections
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

SOL = pg.read_json(sys.argv[1]); D = pg.read_json(sys.argv[2])
GAP = pg.read_json(sys.argv[3])['gap'] if len(sys.argv) > 3 else {}
G = pg.read_json('geo.json')
OPTS = D['opts']

def cross(a, b, c, d):
    def o(p, q, r): return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
    return o(a, b, c) * o(a, b, d) < 0 and o(c, d, a) * o(c, d, b) < 0

# obstacles
inner_obs = [(v['x'], v['y'], v['net']) for v in G['vias']]
lands = [(p['x'], p['y'], p['net']) for p in G['pads'] if p['ref'] in ('U1', 'U2')]
segs = collections.defaultdict(list)          # layer -> (net, a, b)
for k in SOL['sel']:
    o = OPTS[k]
    for s in o['segs']: segs[s[0]].append((o['net'], (s[1], s[2]), (s[3], s[4])))
    for v in o['vias']: inner_obs.append((v[0], v[1], o['net']))
for n, ss in GAP.items():
    for s in ss: segs[SOL['layer'][n]].append((n, (s[0], s[1]), (s[2], s[3])))

def usage(obs, layer):
    out = []
    pts = sorted(obs)
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            (x1, y1, n1), (x2, y2, n2) = pts[i], pts[j]
            if x2 - x1 > 1.2: break
            d = math.hypot(x2 - x1, y2 - y1)
            if d < 0.7 or d > 1.2: continue
            # skip if a third obstacle sits on the centre line (not a channel)
            n = 0
            for (nn, a, b) in segs[layer]:
                if nn in (n1, n2): continue
                if cross((x1, y1), (x2, y2), a, b): n += 1
            if n: out.append((round(d, 3), n, (round(x1, 2), round(y1, 2)), (round(x2, 2), round(y2, 2))))
    return out

def keepout_needed(d, n, w, s):
    return (d - n * w - (n - 1) * s) / 2

def classify(d, n, kind):
    """kind: 'via' (inner) or 'land' (B.Cu, 0.35 land, maybe VIP 0.15 hole)"""
    rows = []
    for (w, s) in ((0.09, 0.09), (0.076, 0.09), (0.076, 0.076)):
        k = keepout_needed(d, n, w, s)
        if kind == 'land':
            std = k >= max(0.175 + s, 0.075 + 0.2) - 1e-9          # 0.35 land with 0.15 VIP hole, 0.2 hole clr
            noh = k >= 0.175 + s - 1e-9                             # land without a via
            rows.append((w, s, round(k, 3), 'std' if std else ('std if no VIP in that land' if noh else 'no')))
        else:
            std = k >= max(0.125 + s, 0.075 + 0.20) - 1e-9           # through 0.25/0.15, hole clr 0.2
            std2 = k >= max(0.175 + s, 0.075 + 0.20) - 1e-9          # through 0.35/0.15 (current VIP)
            std3 = k >= max(0.20 + s, 0.10 + 0.20) - 1e-9            # through 0.40/0.20 (current dog-bone)
            hcmax = k - 0.075
            hdi = k >= max(0.125 + s, 0.05 + 0.15) - 1e-9            # laser 0.10 / 0.25, hole clr 0.15 (blind: not through)
            if std3: c = 'JLC std (even 0.4/0.2 vias)'
            elif std2: c = 'JLC std with 0.35/0.15 vias'
            elif std: c = 'JLC std only with 0.25/0.15 vias'
            elif hcmax >= 0.0 and k >= 0.125 + s: c = f'needs hole-to-track <= {hcmax:.3f} (below JLC 0.2)' + ('; HDI laser blind via would fit' if hdi else '')
            else: c = 'not manufacturable (no via fits)'
            rows.append((w, s, round(k, 3), c))
    return rows

res = {}
for layer in ('I1', 'I4'):
    res[layer] = usage(inner_obs, layer)
resB = usage(lands, 'B')
summ = collections.Counter()
for layer, u in res.items():
    for d, n, a, b in u:
        cls = 'ortho' if d < 0.95 else 'diag'
        summ[(layer, cls, n)] += 1
for d, n, a, b in resB:
    summ[('B(lands)', 'ortho' if d < 0.95 else 'diag', n)] += 1
print('channel usage (layer, type, tracks): count')
for k in sorted(summ): print('  ', k, summ[k])
print('\nrules needed per (type, tracks):')
seen = set()
for (layer, cls, n) in sorted(summ):
    kind = 'land' if layer.startswith('B') else 'via'
    d = 0.8 if cls == 'ortho' else 1.131
    if (kind, cls, n) in seen: continue
    seen.add((kind, cls, n))
    print(f'  {kind:4s} {cls:5s} {n} tracks @ {d} mm:')
    for r in classify(d, n, kind): print('      w/s %.3f/%.3f keep-out<=%.3f -> %s' % r)
pg.write_json(sys.argv[1].replace('.json', '_chan.json'), {'inner': res, 'B': resB})

# ---- per-channel realizability with the ACTUAL via sizes (fixed vias from geo, new vias 0.35/0.15) ----
size = {}
for v in G['vias']: size[(round(v['x'], 2), round(v['y'], 2))] = (v['d'] or 0.4, v['drill'])
for k in SOL['sel']:
    for v in OPTS[k]['vias']: size.setdefault((round(v[0], 2), round(v[1], 2)), (0.35, 0.15))
def ko(p, s, hc=0.2): d, dr = size.get(p, (0.35, 0.15)); return max(d / 2 + s, dr / 2 + hc)
tot = collections.Counter()
for layer, u in res.items():
    for d, n, a, b in u:
        if n < 2: continue
        for (w, s, tag) in ((0.09, 0.09, 'w.09'), (0.076, 0.09, 'w.076')):
            ok = d - ko(a, s) - ko(b, s) >= n * w + (n - 1) * s - 1e-9
            # could it work if both vias were 0.35/0.15 (re-size dog-bones/gap vias)?
            ok2 = d - 2 * max(0.175 + s, 0.075 + 0.2) >= n * w + (n - 1) * s - 1e-9
            tot[('ortho' if d < 0.95 else 'diag', n, tag, 'as-is' if ok else ('ok if vias->0.35/0.15' if ok2 else 'NO'))] += 1
print('\nchannels with >=2 tracks, actual via sizes (type, tracks, track width, verdict): count')
for k in sorted(tot): print('  ', k, tot[k])
