"""Copper current-path analysis for the power-copper test (system python: numpy, scipy, matplotlib).

Input: the JSON written by power_copper_dump.py (per net: per-layer copper union, pads, vias, all in mm).
See test_power_copper.py for the model; this module only does the geometry / flow work.

  neck(...)      min cut of the rasterised copper between a source and a sink pad set (8-neighbour grid graph,
                 Boykov-Kolmogorov edge weights so that a cut's capacity ~ its Euclidean length), per-layer
                 widths of that cut
  via_flow(...)  port of kopt-rs scripts/rex_complete/b3/viaflow.py (B3b, DESIGN-AUTOROUTER.md section 20): via /
                 plated-hole ampacity max-flow between the copper components of the source and sink pads
"""
import collections
import math

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage
from scipy.sparse import csr_matrix
from scipy.sparse.csgraph import breadth_first_order, maximum_flow

OUTER_T_MIL = 1.378           # 1 oz (0.035 mm) F.Cu / B.Cu
INNER_T_MIL = 0.689           # 0.5 oz (0.0175 mm) inner layers
K_OUTER, K_INNER = 0.048, 0.024
MIL = 0.0254
# current-equivalent weight of an inner layer per mm of width, relative to an outer layer: at equal dT an inner
# conductor of area A carries what an outer one of area A * (k_in/k_out)^(1/0.725) carries
INNER_WEIGHT = (K_INNER / K_OUTER) ** (1 / 0.725) * INNER_T_MIL / OUTER_T_MIL
SCALE = 1000                  # integer capacity units per unit edge weight
INF = 1 << 28
BK_ORTH, BK_DIAG = math.pi / 8, math.pi / (8 * math.sqrt(2))
BK_NORM = BK_ORTH + 2 * BK_DIAG   # capacity of a straight cut per pixel of length (0.948)


# ----------------------------------------------------------------------------------------------- IPC-2221
def ipc_current(width_mm, outer, dT=10.0):
    if width_mm <= 0:
        return 0.0
    k, t = (K_OUTER, OUTER_T_MIL) if outer else (K_INNER, INNER_T_MIL)
    return k * dT ** 0.44 * (width_mm / MIL * t) ** 0.725


def ipc_dT(current, widths):
    """dT of parallel conductors {width_mm: outer?} carrying `current` in total: sum_i k_i dT^.44 A_i^.725 = I"""
    s = sum(ipc_current(w, o, 1.0) for w, o in widths)
    if s <= 0:
        return math.inf
    return (current / s) ** (1 / 0.44)


def via_amp(drill_mm, plating=0.025, dT=10.0):
    """IPC-2221 external-conductor ampacity of a via barrel (B3 viaflow.py amp())"""
    A = math.pi * ((drill_mm / 2 + plating) ** 2 - (drill_mm / 2) ** 2) / MIL ** 2
    return K_OUTER * dT ** 0.44 * A ** 0.725


# ----------------------------------------------------------------------------------------------- raster
class Raster:
    def __init__(self, net, layers, pitch, margin=1.5):
        self.net, self.layers, self.p = net, layers, pitch
        pts = [pt for L in net['copper'].values() for poly in L for pt in poly[0]]
        xs, ys = [q[0] for q in pts], [q[1] for q in pts]
        self.x0, self.y0 = min(xs) - margin, min(ys) - margin
        self.W = int(math.ceil((max(xs) + margin - self.x0) / pitch)) + 1
        self.H = int(math.ceil((max(ys) + margin - self.y0) / pitch)) + 1
        self.cu = {L: self.polys(net['copper'].get(L, [])) for L in layers}

    def ij(self, x, y):
        return int(round((y - self.y0) / self.p)), int(round((x - self.x0) / self.p))

    def polys(self, polys):
        """mask of pixels whose centre is inside one of [[outline, hole...], ...] (PIL scanline fill: outlines 1, then
        their holes 0; pixel (i, j) is centred on (x0 + j p, y0 + i p))"""
        img = Image.new('1', (self.W, self.H), 0)
        dr = ImageDraw.Draw(img)
        for rings in polys:
            for k, ring in enumerate(rings):
                if len(ring) >= 3:
                    dr.polygon([((x - self.x0) / self.p, (y - self.y0) / self.p) for x, y in ring], fill=0 if k else 1)
        return np.asarray(img, bool)

    def disc_grow(self, mask, r_mm, layer):
        """copper pixels of `layer` within r_mm of mask"""
        if r_mm <= 0 or not mask.any():
            return mask & self.cu[layer] if r_mm <= 0 else mask
        ii, jj = np.nonzero(mask)
        n = int(math.ceil(r_mm / self.p)) + 1
        i0, i1, j0, j1 = max(ii.min() - n, 0), min(ii.max() + n + 1, self.H), max(jj.min() - n, 0), min(jj.max() + n + 1, self.W)
        d = ndimage.distance_transform_edt(~mask[i0:i1, j0:j1]) * self.p
        out = np.zeros_like(mask)
        out[i0:i1, j0:j1] = (d <= r_mm + 1e-9) & self.cu[layer][i0:i1, j0:j1]
        return out | (mask & self.cu[layer])

    def disc(self, x, y, r_mm, layer):
        m = np.zeros((self.H, self.W), bool)
        i, j = self.ij(x, y)
        n = int(math.ceil(r_mm / self.p))
        i0, i1, j0, j1 = max(i - n, 0), min(i + n + 1, self.H), max(j - n, 0), min(j + n + 1, self.W)
        jj, ii = np.meshgrid(np.arange(j0, j1), np.arange(i0, i1))
        m[i0:i1, j0:j1] = ((ii - i) ** 2 + (jj - j) ** 2) * self.p ** 2 <= r_mm ** 2
        return m & self.cu[layer]


def select(pads, spec, exclude=()):
    """pads matching spec entries 'REF', 'REF.PAD' or '=VALUE' (every footprint of that value)"""
    out = []
    for p in pads:
        nm = f"{p['ref']}.{p['num']}"
        if nm in exclude:
            continue
        if any(s == p['ref'] or s == nm or (s.startswith('=') and p['value'] == s[1:]) for s in spec):
            out.append(p)
    return out


def terminal_masks(R, pads, exempt_mm):
    """per-layer mask of a terminal pad set: pad copper, grown by exempt_mm (pads inside a courtyard)"""
    out = {}
    for L in R.layers:
        acc = np.zeros((R.H, R.W), bool)
        for p in pads:
            if L not in p['poly']:
                continue
            m = R.polys(p['poly'][L])
            if not m.any():  # tiny pad below the pixel pitch: its centre pixel
                m[R.ij(p['x'], p['y'])] = True
            acc |= R.disc_grow(m, exempt_mm if p['courtyard'] else 0.0, L) if exempt_mm else (m & R.cu[L])
        if acc.any():
            out[L] = acc
    return out


# ----------------------------------------------------------------------------------------------- neck (min cut)
def neck(R, src, dst, exempt_mm=1.0, via_exempt_mm=0.5):
    """min cut between pad sets src and dst through all copper layers of the net.

    Returns dict(widths={layer: mm}, at={layer: (x, y)}, eq_outer_mm, same=bool, flow units); widths = copper
    width of the cut on each layer (the parallel necks of the bottleneck cross-section)."""
    layers = [L for L in R.layers if R.cu[L].any()]
    idx, off, n = {}, {}, 0
    for L in layers:
        m = R.cu[L]
        a = -np.ones(m.shape, np.int32)
        k = int(m.sum())
        a[m] = np.arange(n, n + k)
        idx[L], off[L] = a, n
        n += k
    S, T = n, n + 1
    nv = n + 2
    rows, cols, caps = [], [], []

    lw = {L: (1.0 if L in (R.layers[0], R.layers[-1]) else INNER_WEIGHT) for L in layers}
    for L in layers:
        a = idx[L]
        for di, dj, w in ((0, 1, BK_ORTH), (1, 0, BK_ORTH), (1, 1, BK_DIAG), (1, -1, BK_DIAG)):
            H, W = a.shape
            A = a[0:H - di, max(0, -dj):W + min(0, -dj)]
            B = a[di:H, max(0, dj):W + min(0, dj)]
            ok = (A >= 0) & (B >= 0)
            u, v = A[ok], B[ok]
            c = max(1, int(round(SCALE * w * lw[L])))
            rows.append(u); cols.append(v); caps.append(np.full(u.size, c))
            rows.append(v); cols.append(u); caps.append(np.full(u.size, c))

    def link(node, L, mask):
        u = idx[L][mask & (idx[L] >= 0)]
        if u.size:
            rows.append(np.full(u.size, node)); cols.append(u); caps.append(np.full(u.size, INF))
            rows.append(u); cols.append(np.full(u.size, node)); caps.append(np.full(u.size, INF))
        return u.size

    sm = terminal_masks(R, src, exempt_mm)
    dm = terminal_masks(R, dst, exempt_mm)
    same = any(L in dm and (sm[L] & dm[L]).any() for L in sm)
    for L, m in sm.items():
        if L in idx:
            link(S, L, m)
    for L, m in dm.items():
        if L in idx:
            link(T, L, m)
    # vias, and plated holes that are not terminals: zero-resistance links between their layers
    hubs = []
    for v in R.net['vias']:
        hubs.append([(L, R.disc(v['x'], v['y'], d / 2 + via_exempt_mm, L)) for L, d in v['pad'].items() if L in idx])
    term = {(p['ref'], p['num']) for p in src + dst}
    for p in R.net['pads']:
        if p['drill'] > 0 and (p['ref'], p['num']) not in term:
            hubs.append([(L, R.polys(p['poly'][L]) & R.cu[L]) for L in p['poly'] if L in idx])
    for h in hubs:
        node = nv
        if sum(link(node, L, m) > 0 for L, m in h) >= 1:
            nv += 1
    rr = np.concatenate([np.atleast_1d(np.asarray(x, np.int64)) for x in rows])
    cc = np.concatenate([np.atleast_1d(np.asarray(x, np.int64)) for x in cols])
    kk = np.concatenate([np.atleast_1d(np.asarray(x, np.int64)) for x in caps])
    G = csr_matrix((kk.astype(np.int32), (rr, cc)), shape=(nv, nv))
    G.sum_duplicates()
    if same:
        return dict(widths={}, at={}, eq_outer_mm=math.inf, same=True, flow=None)
    if not sm or not dm:
        return dict(widths={}, at={}, eq_outer_mm=0.0, same=False, flow=0, missing=True)
    res = maximum_flow(G, S, T, method='edmonds_karp')  # ~2x faster than dinic on these grids
    F = res.flow if hasattr(res, 'flow') else res.residual
    resid = G - F
    resid.data[resid.data < 0] = 0
    resid.eliminate_zeros()
    reach = np.zeros(nv, bool)
    reach[breadth_first_order(resid, S, directed=True, return_predecessors=False)] = True
    # cut arcs between pixels: reachable -> unreachable, capacity summed per layer
    Gc = G.tocoo()
    cut = reach[Gc.row] & ~reach[Gc.col] & (Gc.row < n) & (Gc.col < n)
    widths, at, pieces = {}, {}, []
    for L in layers:
        nL = int(R.cu[L].sum())
        sel = cut & (Gc.row >= off[L]) & (Gc.row < off[L] + nL)
        if not sel.any():
            continue
        u, c = Gc.row[sel] - off[L], Gc.data[sel]
        per = np.bincount(u, weights=c, minlength=nL)
        img = np.zeros(R.cu[L].shape, float)
        img[R.cu[L]] = per
        lab, k = ndimage.label(ndimage.binary_dilation(img > 0, iterations=2), structure=np.ones((3, 3)))
        tot = 0.0
        for q in range(1, k + 1):
            m = (lab == q) & (img > 0)
            w = img[m].sum() / (SCALE * BK_NORM * lw[L]) * R.p
            ii, jj = np.nonzero(m)
            pieces.append((L, float(w), round(float(R.x0 + jj.mean() * R.p), 2), round(float(R.y0 + ii.mean() * R.p), 2)))
            tot += w
        widths[L] = float(tot)
        big = max((p for p in pieces if p[0] == L), key=lambda p: p[1])
        at[L] = (big[2], big[3])
    pieces.sort(key=lambda p: -p[1])
    eq = sum(w * lw[L] for L, w in widths.items())
    return dict(widths=widths, at=at, pieces=pieces, eq_outer_mm=eq, same=False, flow=int(res.flow_value))


# ----------------------------------------------------------------------------------------------- via max-flow
class MaxFlow:
    def __init__(self):
        self.g = collections.defaultdict(dict)

    def add(self, u, v, c):
        self.g[u][v] = self.g[u].get(v, 0) + c
        self.g[v].setdefault(u, 0)

    def run(self, S, T, inf=1e9):
        f = 0
        while True:
            par = {S: None}
            q = collections.deque([S])
            while q and T not in par:
                u = q.popleft()
                for v, c in self.g[u].items():
                    if c > 1e-9 and v not in par:
                        par[v] = u
                        q.append(v)
            if T not in par:
                return f, set(par)
            v, m = T, inf
            while par[v] is not None:
                m = min(m, self.g[par[v]][v])
                v = par[v]
            v = T
            while par[v] is not None:
                u = par[v]
                self.g[u][v] -= m
                self.g[v][u] += m
                v = u
            f += m
            if f >= inf / 2:
                return f, set()


def via_flow(R, src, dst):
    """B3b viaflow: per layer the net's copper splits into connected components (8-connected raster); a via or plated
    hole joins the components it touches with capacity = barrel ampacity (dT 10 C); max flow from the components of
    the source pads to those of the sink pads that do not share a component with a source (those are 'same layer':
    no layer change on that path). Returns (amps, or None when every sink is same-layer, min-cut [(x, y, drill, A)],
    same-layer sink pads)."""
    INFC = 1e9
    lab = {L: ndimage.label(R.cu[L], structure=np.ones((3, 3)))[0] for L in R.layers}

    def comp(L, x, y):
        i, j = R.ij(x, y)
        if 0 <= i < R.H and 0 <= j < R.W and lab[L][i, j]:
            return (L, int(lab[L][i, j]))
        return None

    def pad_comps(p):
        out = set()
        for L in p['poly']:
            m = R.polys(p['poly'][L])
            ids = set(lab[L][m & (lab[L] > 0)].tolist()) if m.any() else set()
            if not ids:
                c = comp(L, p['x'], p['y'])
                ids = {c[1]} if c else set()
            out |= {(L, k) for k in ids}
        return out

    F = MaxFlow()
    cutinfo = {}
    for k, v in enumerate(R.net['vias']):
        a = via_amp(v['drill'])
        F.add(('vin', k), ('vout', k), a)
        cutinfo[(('vin', k), ('vout', k))] = (round(v['x'], 2), round(v['y'], 2), v['drill'], round(a, 2))
        for L in v['pad']:
            c = comp(L, v['x'], v['y'])
            if c:
                F.add(c, ('vin', k), INFC)
                F.add(('vout', k), c, INFC)
    term = {(p['ref'], p['num']) for p in src + dst}
    for p in R.net['pads']:
        if p['drill'] > 0 and (p['ref'], p['num']) not in term:
            a = via_amp(p['drill'])
            hi, ho = ('pin', p['ref'], p['num']), ('pout', p['ref'], p['num'])
            F.add(hi, ho, a)
            cutinfo[(hi, ho)] = (round(p['x'], 2), round(p['y'], 2), p['drill'], round(a, 2))
            for c in pad_comps(p):
                F.add(c, hi, INFC)
                F.add(ho, c, INFC)
    sr = set().union(*[pad_comps(p) for p in src]) if src else set()
    dr = set()
    same = []
    for p in dst:  # as viaflow.py: a sink on a source component needs no layer change; the others are flowed to
        c = pad_comps(p)
        if c & sr:
            same.append(f"{p['ref']}.{p['num']}")
        else:
            dr |= c
    if not dr:
        return None, [], same
    for c in sr:
        F.add('S', c, INFC)
    for c in dr:
        F.add(c, 'T', INFC)
    fl, reach = F.run('S', 'T', INFC)
    cut = [cutinfo[e] for e in cutinfo if e[0] in reach and e[1] not in reach]
    return fl, cut, same


# ----------------------------------------------------------------------------------------------- one rail
def analyse_rail(dump_path, rail):
    """rail: dict(net, pitch, src [spec], clusters {name: [spec]}, exempt_mm, via_exempt_mm) -> {cluster: result}"""
    import json
    with open(dump_path) as f:
        d = json.load(f)
    net = d['nets'][rail['net']]
    R = Raster(net, d['layers'], rail['pitch'])
    src = select(net['pads'], rail['src'])
    names = {f"{p['ref']}.{p['num']}" for p in src}
    out = {}
    for cname, spec in rail['clusters'].items():
        dst = select(net['pads'], spec, names)
        r = neck(R, src, dst, rail.get('exempt_mm', 1.0), rail.get('via_exempt_mm', 0.5))
        r['n_src'], r['n_dst'] = len(src), len(dst)
        r['outer'] = {L: L in (d['layers'][0], d['layers'][-1]) for L in r['widths']}
        r['via_A'], r['via_cut'], r['via_same'] = via_flow(R, src, dst) if src and dst else (0.0, [], [])
        out[cname] = r
    return out
