"""DDR3 routed length / skew rules, IMX6DQ6SDLHDG Rev.3 section 3.5 "DDR routing rules", Table 3-3
"DDR3 routing by byte group" (pp. 41-42; Table 3-2 "routing by the same length" is the alternative scheme and is
not tested). Values in the guide are mils; 1 mil = 0.0254 mm.

  Clock         DRAM_SDCLK[1:0](_B)     max 2.25 in; all clock signals matched +-5 mil
  Addr/Cmd      DRAM_A, SDBA, RAS, CAS, SDWE     Clock(min) - 200 mil <= L <= Clock(min); matched +-25 mil
  Byte group n  DRAM_D[8n+7:8n], DQMn, SDQSn(_B) L <= Clock(min); matched +-25 mil; DQS pair matched +-10 mil
  Control       DRAM_CS, SDCKE, SDODT   Clock(min) - 200 mil <= L <= Clock(min); matched +-50 mil
  Clock(min) = the shortest clock-group signal (Table 3-3 note 1).

Length measured = routed path from the i.MX6 ball (U1) to the DRAM ball, i.e. the shortest connected path through
the net's tracks and arcs plus via barrels. A via counts the stackup distance between the copper layers where
the path enters and leaves it (copper mid-planes from the board stackup), not the full drill. Pad-to-die lengths
are added when the footprint pads carry them; this board's U1/U2 footprints have none, so package lengths are
not included. Stubs (CLK termination R3, CKE/RESET pull-downs) are off the U1->DRAM path and are not counted,
the assertion messages give them for information.

Groups come from the U1 ball functions (DRAM_D<n> -> byte lane n // 8), not from net names, so swapping bits
within a lane is handled. Every DRAM part on a net (any U other than U1) gives its own U1->DRAM length, so a T
topology is checked branch by branch (every branch must meet the rule). For fly-by (several DRAMs at different
distances on the address/clock bus) each DRAM is likewise compared with its own clock length; Table 3-3 is
written for T / point-to-point, so that reading is ours. This board has one x16 DRAM (U2), point-to-point.

"Match the signals +-T" is read strictly: the spread (max - min) of the group must be <= T. The message also
says whether the looser reading holds (every member within +-T of a common target, i.e. spread <= 2T).
"""
import heapq
import json
import math
import re
from collections import defaultdict

import pytest

MIL = 0.0254
CLK_MAX = 2250 * MIL          # 2.25 in
CLK_MATCH = 5 * MIL
DQS_PAIR = 10 * MIL
LANE_MATCH = 25 * MIL
ADDR_MATCH = 25 * MIL
CTRL_MATCH = 50 * MIL
WINDOW = 200 * MIL            # Clock(min) - 200 mil

LANES = range(8)
CLK_PAIRS = range(2)

ADDR_RE = r'DRAM_(A\d+|SDBA\d|RAS|CAS|SDWE)'
CTRL_RE = r'DRAM_(CS\d|SDCKE\d|SDODT\d)'


# ----------------------------------------------------------------------------------------------- length model
def _seg_dist(px, py, x1, y1, x2, y2):
    dx, dy = x2 - x1, y2 - y1
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / L2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy)), t


class Router:
    """per-net graph of tracks, via barrels and pads; shortest U1 ball -> DRAM ball path"""

    def __init__(self, raw):
        self.routing = raw['routing']
        self.z = raw['stackup_z']
        self.fp = raw['footprints']
        self.die = {f'{ref}.{p["num"]}': p.get('die', 0.0) for ref, f in self.fp.items() for p in f['pads']}
        self.padlayers = {f'{ref}.{p["num"]}': p['layers'] for ref, f in self.fp.items() for p in f['pads']}
        self._cache = {}

    def _graph(self, net):
        if net in self._cache:
            return self._cache[net]
        r = self.routing.get(net, {'tracks': [], 'vias': []})
        g = defaultdict(list)
        total = 0.0

        def edge(a, b, w, via=False):
            g[a].append((b, w, via))
            g[b].append((a, w, via))

        def pt(lay, x, y):
            return ('pt', lay, round(x, 3), round(y, 3))

        tracks = r['tracks']
        for lay, x1, y1, x2, y2, ln, w, h1, h2 in tracks:
            a, b = pt(lay, x1, y1), pt(lay, x2, y2)
            edge(a, b, ln)
            total += ln
            for h in h1:
                edge(a, ('pad', h), 0.0)
            for h in h2:
                edge(b, ('pad', h), 0.0)
        # copper overlap of the same layer (as KiCad's connectivity): a track end lying on the middle of another
        # straight track (T junction, split there) or within half a width of its end (tiny gap, bridged)
        for i, (lay, x1, y1, x2, y2, ln, w, _, _) in enumerate(tracks):
            if abs(ln - math.hypot(x2 - x1, y2 - y1)) > 1e-4:
                continue  # arc
            for j, (lay2, a1, b1, a2, b2, _, w2, _, _) in enumerate(tracks):
                if j == i or lay2 != lay:
                    continue
                for px, py in ((a1, b1), (a2, b2)):
                    d, t = _seg_dist(px, py, x1, y1, x2, y2)
                    if d >= max(w, w2) / 2:
                        continue
                    p = pt(lay, px, py)
                    if t * ln <= 1e-3:
                        edge(p, pt(lay, x1, y1), math.hypot(px - x1, py - y1))
                    elif t * ln >= ln - 1e-3:
                        edge(p, pt(lay, x2, y2), math.hypot(px - x2, py - y2))
                    else:
                        edge(p, pt(lay, x1, y1), t * ln)
                        edge(p, pt(lay, x2, y2), (1 - t) * ln)
        # vias: one node per copper layer, barrel edges between consecutive layers (stackup distance)
        ends = [(pt(t[0], t[1], t[2]), t[0], t[1], t[2]) for t in tracks] + \
               [(pt(t[0], t[3], t[4]), t[0], t[3], t[4]) for t in tracks]
        order = sorted(self.z, key=self.z.get) if self.z else []
        for k, (x, y, top, bot, dia, hits) in enumerate(r['vias']):
            span = order[order.index(top):order.index(bot) + 1] if top in order and bot in order else [top, bot]
            for la, lb in zip(span, span[1:]):
                edge(('via', k, la), ('via', k, lb), abs(self.z.get(lb, 0.0) - self.z.get(la, 0.0)), True)
            for node, lay, ex, ey in ends:
                if lay in span and math.hypot(ex - x, ey - y) <= dia / 2 + 1e-3:
                    edge(node, ('via', k, lay), 0.0)
            for h in hits:
                for lay in self.padlayers.get(h, ()):
                    if lay in span:
                        edge(('pad', h), ('via', k, lay), 0.0)
        self._cache[net] = (g, total)
        return g, total

    def path(self, net, src, dst):
        """U1 pad name -> DRAM pad name: (routed length mm, of which via barrels mm), (None, None) when not
        connected. Pad-to-die lengths of both pads are added to the length."""
        g, _ = self._graph(net)
        s, t = ('pad', src), ('pad', dst)
        dist, heap = {s: 0.0}, [(0.0, 0.0, 0, s)]
        n = 0
        while heap:
            d, vd, _, u = heapq.heappop(heap)
            if u == t:
                return d + self.die.get(src, 0.0) + self.die.get(dst, 0.0), vd
            if d > dist.get(u, math.inf):
                continue
            for v, w, isvia in g.get(u, ()):
                nd = d + w
                if nd < dist.get(v, math.inf):
                    dist[v] = nd
                    n += 1
                    heapq.heappush(heap, (nd, vd + (w if isvia else 0.0), n, v))
        return None, None

    def total(self, net):
        return self._graph(net)[1]


class Ddr:
    """U1 DDR balls grouped per Table 3-3, with their U1 -> DRAM routed lengths"""

    def __init__(self, board, router):
        self.board = board
        self.router = router
        self.sig = {}       # canonical U1 function -> (ball, net)
        for p in board.u1:
            if board.is_nc(p.net):
                continue
            for a in board._alts(p.func):
                if a.startswith('DRAM_'):
                    self.sig[a] = (p.ball, p.net)
        self.len = {}       # (func, dram ref) -> mm or None
        self.barrel = {}    # (func, dram ref) -> via barrel part of len
        self.drams = set()
        for f, (ball, net) in self.sig.items():
            for c, pin in board.nodes(net):
                if c.kind == 'U' and c.ref != 'U1' and not board.is_power(net):
                    self.drams.add(c.ref)
                    self.len[(f, c.ref)], self.barrel[(f, c.ref)] = router.path(net, f'U1.{ball}',
                                                                                 f'{c.ref}.{pin}')

    def funcs(self, regex):
        r = re.compile(regex)
        return sorted((f for f in self.sig if r.fullmatch(f)), key=_natkey)

    def members(self, funcs):
        """[(func, dram, mm)] for every DRAM branch of the given functions"""
        return [(f, d, self.len[(f, d)]) for f in funcs for d in sorted(self.drams) if (f, d) in self.len]

    def clk_funcs(self):
        return self.funcs(r'DRAM_SDCLK_\d(_B)?')

    def clk_min(self, dram):
        ls = [l for f, d, l in self.members(self.clk_funcs()) if d == dram and l is not None]
        return min(ls) if ls else None

    def lane_funcs(self, n):
        return [f for f in self.funcs(r'DRAM_(D\d+|DQM\d|SDQS\d(_B)?)')
                if (f.startswith('DRAM_D') and f[6:].isdigit() and int(f[6:]) // 8 == n)
                or f in (f'DRAM_DQM{n}', f'DRAM_SDQS{n}', f'DRAM_SDQS{n}_B')]

    def stub(self, f, dram):
        """track length of the net that is not on the U1 -> dram path (stubs, other branches)"""
        net = self.sig[f][1]
        k = (f, dram)
        return self.router.total(net) - ((self.len.get(k) or 0.0) - (self.barrel.get(k) or 0.0))


def _natkey(s):
    return [int(t) if t.isdigit() else t for t in re.split(r'(\d+)', s)]


def mm(v):
    return f'{v:.3f} mm ({v / MIL:.1f} mil)'


def short(f):
    return f.replace('DRAM_', '')


@pytest.fixture(scope='module')
def ddr(board, pcb, kicad_out):
    raw = json.loads((kicad_out / 'pcb.json').read_text())
    if 'routing' not in raw:
        pytest.skip('needs-measurement: pcb_dump.py output has no per-track routing data')
    if not raw.get('stackup_z'):
        pytest.skip('needs-measurement: board has no stackup, via barrel lengths unknown')
    d = Ddr(board, Router(raw))
    if not d.drams:
        pytest.skip('not-applicable: no DRAM part on the U1 DRAM_* nets')
    return d


def _missing(members):
    return [f'{short(f)}->{d}' for f, d, l in members if l is None]


def _match(members, tol, what):
    ok = [(f, d, l) for f, d, l in members if l is not None]
    assert not _missing(members), f'{what}: not routed U1->DRAM: {_missing(members)}'
    lo = min(ok, key=lambda m: m[2])
    hi = max(ok, key=lambda m: m[2])
    spread = hi[2] - lo[2]
    table = ', '.join(f'{short(f)}{"" if len(set(d for _, d, _ in ok)) == 1 else "@" + d}={l:.3f}'
                      for f, d, l in ok)
    assert spread <= tol + 1e-6, (
        f'{what}: spread {mm(spread)} > +-{tol / MIL:.0f} mil ({tol:.3f} mm); shortest {short(lo[0])} '
        f'{mm(lo[2])}, longest {short(hi[0])} {mm(hi[2])}; looser reading (spread <= 2x tol) '
        f'{"holds" if spread <= 2 * tol + 1e-6 else "fails too"}. Lengths mm: {table}')
    return spread


# ----------------------------------------------------------------------------------------------- tests
def test_ddr_len_topology_routed(ddr):
    """Every connected U1 DRAM_* signal of Table 3-3 has a routed path to each DRAM it reaches.
    Reports the topology (DRAM count per signal) and off-path stub lengths."""
    groups = ddr.clk_funcs() + ddr.funcs(ADDR_RE) + ddr.funcs(CTRL_RE) + \
        [f for n in LANES for f in ddr.lane_funcs(n)]
    members = ddr.members(groups)
    no_dram = [short(f) for f in groups if not any(m[0] == f for m in members)]
    assert not no_dram, f'U1 DRAM signals with no DRAM ball on the net: {no_dram}'
    assert not _missing(members), f'not routed U1->DRAM: {_missing(members)}'
    per = defaultdict(set)
    for f, d, _ in members:
        per[f].add(d)
    multi = {short(f): sorted(ds) for f, ds in per.items() if len(ds) > 1}
    stubs = {short(f): round(ddr.stub(f, d), 3) for f, d, _ in members if ddr.stub(f, d) > 0.05}
    barrel = max(members, key=lambda m: ddr.barrel[(m[0], m[1])])
    print(f'DRAMs {sorted(ddr.drams)}; multi-DRAM signals {multi or "none (point-to-point)"}; off-path track mm '
          f'{stubs}; largest via-barrel share {short(barrel[0])} {ddr.barrel[(barrel[0], barrel[1])]:.3f} mm')


@pytest.mark.parametrize('pair', CLK_PAIRS, ids=lambda n: f'SDCLK{n}')
def test_ddr_len_clock_max(ddr, pair):
    """Table 3-3 Clock: DRAM_SDCLK[1:0] / _B 'short as possible', max 2.25 in (57.15 mm)."""
    fs = [f for f in ddr.clk_funcs() if re.fullmatch(rf'DRAM_SDCLK_{pair}(_B)?', f)]
    if not fs:
        pytest.skip(f'not-applicable: DRAM_SDCLK_{pair} pair unconnected (used: {[short(f) for f in ddr.clk_funcs()]})')
    m = ddr.members(fs)
    assert not _missing(m), f'not routed: {_missing(m)}'
    long = [(f, d, l) for f, d, l in m if l > CLK_MAX]
    msg = ', '.join(f'{short(f)}->{d} {mm(l)}' for f, d, l in m)
    assert not long, f'clock longer than 2.25 in ({mm(CLK_MAX)}): {msg}'


@pytest.mark.parametrize('pair', CLK_PAIRS, ids=lambda n: f'SDCLK{n}')
def test_ddr_len_clock_pair_skew(ddr, pair):
    """Table 3-3 Clock: 'Match the signals +-5 mils', applied here to the P/N of one clock pair."""
    fs = [f for f in ddr.clk_funcs() if re.fullmatch(rf'DRAM_SDCLK_{pair}(_B)?', f)]
    if not fs:
        pytest.skip(f'not-applicable: DRAM_SDCLK_{pair} pair unconnected')
    for d in sorted(ddr.drams):
        m = [x for x in ddr.members(fs) if x[1] == d]
        if m:
            _match(m, CLK_MATCH, f'SDCLK{pair} pair @ {d}')


def test_ddr_len_clock_pair_to_pair(ddr):
    """Table 3-3 Clock: 'Match the signals +-5 mils' across all clock signals (both pairs)."""
    pairs = {re.match(r'DRAM_SDCLK_(\d)', f).group(1) for f in ddr.clk_funcs()}
    if len(pairs) < 2:
        pytest.skip(f'not-applicable: only clock pair(s) {sorted(pairs)} connected, nothing to match pair-to-pair')
    for d in sorted(ddr.drams):
        _match([x for x in ddr.members(ddr.clk_funcs()) if x[1] == d], CLK_MATCH, f'all SDCLK @ {d}')


def _lane(ddr, n):
    fs = ddr.lane_funcs(n)
    if not fs:
        pytest.skip(f'not-applicable: byte lane {n} (DRAM_D{8 * n}..D{8 * n + 7}) unconnected')
    m = ddr.members(fs)
    ds = sorted({d for _, d, _ in m})
    return fs, m, ds


@pytest.mark.parametrize('n', LANES, ids=lambda n: f'lane{n}')
def test_ddr_len_dqs_pair_skew(ddr, n):
    """Table 3-3 Byte group: 'Match the differential signals of DQS +-10 mils' (DRAM_SDQSn vs DRAM_SDQSn_B)."""
    fs, m, ds = _lane(ddr, n)
    dqs = [x for x in m if x[0] in (f'DRAM_SDQS{n}', f'DRAM_SDQS{n}_B')]
    if len({x[0] for x in dqs}) < 2:
        pytest.skip(f'needs-judgement: lane {n} DQS pair incomplete: {[short(x[0]) for x in dqs]}')
    for d in ds:
        _match([x for x in dqs if x[1] == d], DQS_PAIR, f'SDQS{n} pair @ {d}')


@pytest.mark.parametrize('n', LANES, ids=lambda n: f'lane{n}')
def test_ddr_len_byte_lane_match(ddr, n):
    """Table 3-3 Byte group n+1: DRAM_D[8n+7:8n], DQMn, SDQSn, SDQSn_B 'Match the signals of each byte group
    +-25 mils' (DQS P and N included)."""
    fs, m, ds = _lane(ddr, n)
    for d in ds:
        _match([x for x in m if x[1] == d], LANE_MATCH, f'byte lane {n} @ {d}')


@pytest.mark.parametrize('n', LANES, ids=lambda n: f'lane{n}')
def test_ddr_len_byte_lane_max(ddr, n):
    """Table 3-3 Byte group: Length max = Clock(min), the shortest clock signal to the same DRAM."""
    fs, m, ds = _lane(ddr, n)
    assert not _missing(m), f'not routed: {_missing(m)}'
    bad = []
    for d in ds:
        cmin = ddr.clk_min(d)
        if cmin is None:
            pytest.skip(f'needs-measurement: no routed clock to {d}, Clock(min) unknown')
        f, _, l = max((x for x in m if x[1] == d), key=lambda x: x[2])
        if l > cmin + 1e-6:
            bad.append(f'{d}: longest {short(f)} {mm(l)} > Clock(min) {mm(cmin)} by {mm(l - cmin)}')
        else:
            print(f'lane {n} @ {d}: longest {short(f)} {mm(l)} <= Clock(min) {mm(cmin)}')
    assert not bad, f'byte lane {n} longer than the clock: ' + '; '.join(bad)


def _window(ddr, regex, what):
    fs = ddr.funcs(regex)
    if not fs:
        pytest.skip(f'not-applicable: no {what} signals connected')
    m = ddr.members(fs)
    assert not _missing(m), f'not routed: {_missing(m)}'
    bad, worst = [], []
    for d in sorted({x[1] for x in m}):
        cmin = ddr.clk_min(d)
        if cmin is None:
            pytest.skip(f'needs-measurement: no routed clock to {d}, Clock(min) unknown')
        lo_lim = cmin - WINDOW
        mine = [x for x in m if x[1] == d]
        for f, _, l in mine:
            if l > cmin + 1e-6 or l < lo_lim - 1e-6:
                bad.append(f'{short(f)}={l:.3f}')
        lo = min(mine, key=lambda x: x[2])
        hi = max(mine, key=lambda x: x[2])
        worst.append(f'{d}: window [{lo_lim:.3f}, {cmin:.3f}] mm (Clock(min) - 200 mil .. Clock(min)); '
                     f'shortest {short(lo[0])} {mm(lo[2])}, longest {short(hi[0])} {mm(hi[2])}')
    assert not bad, f'{what} outside the Table 3-3 window: ' + '; '.join(worst) + f'; outside (mm): {bad}'
    print('; '.join(worst))


def test_ddr_len_addr_cmd_window(ddr):
    """Table 3-3 Address and Command (DRAM_A[15:0], SDBA[2:0], RAS, CAS, SDWE): Clock(min) - 200 mil <= L <=
    Clock(min)."""
    _window(ddr, ADDR_RE, 'address/command')


def test_ddr_len_addr_cmd_match(ddr):
    """Table 3-3 Address and Command: 'Match the signals +-25 mils'."""
    fs = ddr.funcs(ADDR_RE)
    if not fs:
        pytest.skip('not-applicable: no address/command signals connected')
    for d in sorted(ddr.drams):
        m = [x for x in ddr.members(fs) if x[1] == d]
        if m:
            _match(m, ADDR_MATCH, f'address/command @ {d}')


def test_ddr_len_ctrl_window(ddr):
    """Table 3-3 Control (DRAM_CS[1:0], SDCKE[1:0], SDODT[1:0]): Clock(min) - 200 mil <= L <= Clock(min)."""
    _window(ddr, CTRL_RE, 'control')


def test_ddr_len_ctrl_match(ddr):
    """Table 3-3 Control: 'Match the signals +-50 mils'."""
    fs = ddr.funcs(CTRL_RE)
    if not fs:
        pytest.skip('not-applicable: no control signals connected')
    for d in sorted(ddr.drams):
        m = [x for x in ddr.members(fs) if x[1] == d]
        if m:
            _match(m, CTRL_MATCH, f'control @ {d}')
