"""Turn a topological solution into sketch polylines with a rubber-band relaxation:
points (balls, via sites, pass-throughs) are fixed; in every gap a net is pulled toward the straight
line between its neighbours, but stays inside its gap, in its solved left-to-right order, and at
least one track pitch from its neighbours in that gap."""
from collections import defaultdict

def sketch(M, sol, iters=400):
    L = M['lines']; P = M['points']; G = {g['id']: g for g in M['gaps']}
    tr = M['params']['track']
    def ws(y):
        return tr['field'] if (y <= M['params']['B_LO'] or y >= M['params']['B_HI']) else tr['gap']
    paths = {n: s['path'] for n, s in sol['sol'].items()}
    X = {}; fixed = {}; rng = {}
    for n, pth in paths.items():
        x0, x1 = pth[0]['pos'], pth[-1]['pos']
        for i, p in enumerate(pth):
            if p['kind'] == 'gap':
                g = G[p['id']]; w, s = ws(L[g['k']]); lo, hi = g['xa'] + w / 2, g['xb'] - w / 2
                if hi < lo: lo = hi = (g['xa'] + g['xb']) / 2
                rng[(n, i)] = (lo, hi)
                t = i / max(1, len(pth) - 1)
                X[(n, i)] = min(hi, max(lo, x0 + t * (x1 - x0)))
            else:
                X[(n, i)] = p['pos']; fixed[(n, i)] = True
    groups = defaultdict(list)            # gap id -> [(rank, n, i)]
    for n, pth in paths.items():
        for i, p in enumerate(pth):
            if p['kind'] == 'gap': groups[p['id']].append((p['rank'], n, i))
    for g in groups.values(): g.sort()
    for _ in range(iters):
        for n, pth in paths.items():
            for i in range(1, len(pth) - 1):
                if (n, i) in fixed: continue
                lo, hi = rng[(n, i)]
                X[(n, i)] = min(hi, max(lo, 0.5 * (X[(n, i - 1)] + X[(n, i + 1)])))
        for gid, lst in groups.items():
            if len(lst) < 2: continue
            g = G[gid]; w, s = ws(L[g['k']]); pitch = w + s
            xs = [X[(n, i)] for _, n, i in lst]
            lo, hi = rng[(lst[0][1], lst[0][2])]
            for j in range(1, len(xs)): xs[j] = max(xs[j], xs[j - 1] + pitch)
            if xs[-1] > hi: xs[-1] = hi
            for j in range(len(xs) - 2, -1, -1): xs[j] = min(xs[j], xs[j + 1] - pitch)
            if xs[0] < lo:
                xs[0] = lo
                for j in range(1, len(xs)): xs[j] = max(xs[j], xs[j - 1] + pitch)
            for (_, n, i), x in zip(lst, xs): X[(n, i)] = x
    nets = {}
    for n, pth in paths.items():
        nets[n] = [dict(x=X[(n, i)], y=L[p['k']], kind=p['kind'], out_layer=p.get('out_layer'), id=p['id'], l=p.get('l'))
                   for i, p in enumerate(pth)]
    congested = []
    for gid, lst in groups.items():
        if len(lst) >= 2:
            g = G[gid]
            congested.append(dict(x=(g['xa'] + g['xb']) / 2, y=L[g['k']], layer=g['l'], cap=g['cap00'],
                                  order=[n for _, n, _ in lst]))
    vias = []
    for n, pts in nets.items():
        for i, p in enumerate(pts):
            if p['kind'] == 'site':
                vias.append(dict(net=n, x=P[p['id']]['x'], y=P[p['id']]['y'], kind='via'))
            if p['kind'] in ('start', 'end'):
                into = pts[i - 1]['out_layer'] if i > 0 else None
                outl = p.get('out_layer')
                if (p['kind'] == 'start' and outl not in (None, 'B')) or (p['kind'] == 'end' and into not in (None, 'B')):
                    vias.append(dict(net=n, x=P[p['id']]['x'], y=P[p['id']]['y'], kind='vip'))
    return nets, congested, vias
