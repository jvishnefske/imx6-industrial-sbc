"""Standard routing feature generators (pure geometry, no pcbnew).

Every generator returns a Feature: lists of Track / Via primitives plus a shapely keep-out (copper + clearance).
All tracks are 0 / 90 / 45 degree only.  Coordinates in mm, KiCad orientation (y grows downward).

  dogbone, via_in_pad, neckdown, offset_polyline, bus, bus_shift, comb, bump, wiggle, trombone,
  pair_meander, bus_meander, pair_breakout_diag
Use check(features, obstacles) for an exact DRC-style clearance check (shapely).
"""
import math
from dataclasses import dataclass, field
import shapely
from shapely.geometry import LineString, Point
from shapely.ops import unary_union

SQ2 = math.sqrt(2)
CLR = 0.09


@dataclass
class Track:
    net: str; layer: str; x1: float; y1: float; x2: float; y2: float; w: float
    def geom(self, extra=0.0):
        return LineString([(self.x1, self.y1), (self.x2, self.y2)]).buffer(self.w / 2 + extra, quad_segs=8)
    def length(self):
        return math.hypot(self.x2 - self.x1, self.y2 - self.y1)


@dataclass
class Via:
    net: str; x: float; y: float; d: float = 0.35; drill: float = 0.15
    def geom(self, extra=0.0):
        return Point(self.x, self.y).buffer(self.d / 2 + extra, quad_segs=16)


@dataclass
class Feature:
    name: str
    tracks: list = field(default_factory=list)
    vias: list = field(default_factory=list)
    y_bus: float = 0.0                      # comb: y where every lane is on its bus slot
    spine: list = field(default_factory=list)
    meander_hook: dict = field(default_factory=dict)
    def keepout(self, clr=CLR):
        g = [t.geom(clr) for t in self.tracks] + [v.geom(clr) for v in self.vias]
        return unary_union(g) if g else shapely.GeometryCollection()
    def length(self, net=None):
        return sum(t.length() for t in self.tracks if net is None or t.net == net)
    def __add__(self, o):
        return Feature(self.name + '+' + o.name, self.tracks + o.tracks, self.vias + o.vias)


def _snap_dir(dx, dy):
    """assert a segment is 0/45/90 deg"""
    if abs(dx) < 1e-9 or abs(dy) < 1e-9 or abs(abs(dx) - abs(dy)) < 1e-6:
        return True
    raise ValueError(f'segment not 0/45/90: d=({dx:.4f},{dy:.4f})')


def polyline_tracks(pts, net, layer, w, check=True):
    out = []
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        if math.hypot(x2 - x1, y2 - y1) < 1e-6:
            continue
        if check:
            _snap_dir(x2 - x1, y2 - y1)
        out.append(Track(net, layer, x1, y1, x2, y2, w))
    return out


def merge_collinear(pts, tol=1e-6):
    out = [pts[0]]
    for p in pts[1:]:
        if math.hypot(p[0] - out[-1][0], p[1] - out[-1][1]) < tol:
            continue
        if len(out) >= 2:
            (ax, ay), (bx, by) = out[-2], out[-1]
            if abs((bx - ax) * (p[1] - ay) - (by - ay) * (p[0] - ax)) < tol:
                out[-1] = p
                continue
        out.append(p)
    return out


# ---------------------------------------------------------------- BGA escapes
DIRS = {'NE': (1, -1), 'NW': (-1, -1), 'SE': (1, 1), 'SW': (-1, 1)}


def dogbone(net, ball, direction='SE', pitch=0.8, via=(0.35, 0.15), w=0.076):
    sx, sy = DIRS[direction]
    vx, vy = ball[0] + sx * pitch / 2, ball[1] + sy * pitch / 2
    return Feature('dogbone', [Track(net, 'B', ball[0], ball[1], vx, vy, w)], [Via(net, vx, vy, *via)])


def via_in_pad(net, ball, via=(0.35, 0.15)):
    return Feature('via_in_pad', [], [Via(net, ball[0], ball[1], *via)])


def neckdown(net, layer, p0, p1, w0=0.076, w1=0.1, at=0.15):
    """straight segment p0->p1, width w0 for the first `at` mm then w1 (short, on a straight)"""
    L = math.hypot(p1[0] - p0[0], p1[1] - p0[1]); _snap_dir(p1[0] - p0[0], p1[1] - p0[1])
    t = min(1.0, at / L) if L > 0 else 1.0
    pm = (p0[0] + t * (p1[0] - p0[0]), p0[1] + t * (p1[1] - p0[1]))
    tr = [Track(net, layer, p0[0], p0[1], pm[0], pm[1], w0)]
    if t < 1:
        tr.append(Track(net, layer, pm[0], pm[1], p1[0], p1[1], w1))
    return Feature('neckdown', tr)


# ---------------------------------------------------------------- parallel geometry
def offset_polyline(pts, d):
    """offset a 0/45/90 polyline by d (left of travel positive) with mitred joins: lanes stay parallel and
    nested corners stay concentric, like a bus."""
    pts = merge_collinear(pts)
    segs = []
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        L = math.hypot(x2 - x1, y2 - y1); ux, uy = (x2 - x1) / L, (y2 - y1) / L
        nx, ny = -uy, ux
        segs.append(((x1 + d * nx, y1 + d * ny), (ux, uy)))
    out = [segs[0][0]]
    for k in range(1, len(segs)):
        (p, u), (q, v) = segs[k - 1], segs[k]
        den = u[0] * v[1] - u[1] * v[0]
        if abs(den) < 1e-12:
            out.append(q); continue
        t = ((q[0] - p[0]) * v[1] - (q[1] - p[1]) * v[0]) / den
        out.append((p[0] + t * u[0], p[1] + t * u[1]))
    (x2, y2) = pts[-1]; (x1, y1) = pts[-2]
    L = math.hypot(x2 - x1, y2 - y1); ux, uy = (x2 - x1) / L, (y2 - y1) / L
    out.append((x2 - d * uy, y2 + d * ux))
    return out


def bus(nets, spine, layer, pitch=0.2, w=0.1, pairs=None, pair_pitch=None):
    """lanes = parallel offsets of the spine, slot k at (k-(N-1)/2)*pitch (left->right as seen travelling +y
    means increasing x for a downward spine).  pairs: list of (P,N) kept at pair_pitch (lane slots then
    collapse to the pair pitch)."""
    N = len(nets)
    slots = [(k - (N - 1) / 2) * pitch for k in range(N)]
    if pairs and pair_pitch:
        # re-space so each pair is exactly pair_pitch apart, others at pitch
        pos, x = [], 0.0
        for k, n in enumerate(nets):
            if k:
                prev = nets[k - 1]
                x += pair_pitch if any({prev, n} == {p, q} for p, q in pairs) else pitch
            pos.append(x)
        c = (pos[0] + pos[-1]) / 2
        slots = [p - c for p in pos]
    f = Feature('bus')
    sgn = 1.0
    if spine[-1][1] > spine[0][1]:
        sgn = -1.0                        # travelling +y: left-normal points -x, so negate to get +x for k>
    for n, s in zip(nets, slots):
        f.tracks += polyline_tracks(offset_polyline(spine, sgn * s), n, layer, w)
    return f


def bus_shift(nets, x0, y0, shift, y_len, layer, pitch=0.2, w=0.1):
    """a bus running +y that makes one 45 deg lateral shift of `shift` mm (concentric mitred corner set)"""
    spine = [(x0, y0), (x0, y0 + y_len / 2 - abs(shift) / 2), (x0 + shift, y0 + y_len / 2 + abs(shift) / 2),
             (x0 + shift, y0 + y_len)]
    return bus(nets, spine, layer, pitch, w)


def comb(nets, terms, slot_y, slot_x, layer, w=0.1, diag_last=True):
    """fan-in from terminals (x,y) to bus slots (slot_x[k], slot_y): one vertical leg + one 45 deg jog per net.
    Rejects specs whose terminal order != slot order or whose jog does not fit (|dx| > dy)."""
    order_t = sorted(range(len(terms)), key=lambda k: terms[k][0])
    order_s = sorted(range(len(terms)), key=lambda k: slot_x[k])
    if order_t != order_s:
        raise ValueError('comb: terminal order does not match lane order')
    # 45 deg legs of neighbours that shift the same way must sit on lines x-+y=c at least (w+clr)*sqrt2 apart
    # in c (perpendicular spacing), exactly like the mitred corners of a bus.  Diagonals end at y_end >= slot_y
    # staggered accordingly; every lane is vertical below its own y_end.
    req = (w + CLR + 0.01) * SQ2
    yend = {k: slot_y for k in range(len(nets))}
    right = sorted([k for k in range(len(nets)) if slot_x[k] - terms[k][0] > 1e-9], key=lambda k: -slot_x[k])
    left = sorted([k for k in range(len(nets)) if slot_x[k] - terms[k][0] < -1e-9], key=lambda k: slot_x[k])
    for grp, sgn in ((right, 1), (left, -1)):
        prev_c = None
        for k in grp:                                   # outermost lane first
            c = sgn * slot_x[k] - yend[k]                # line: sgn*x - y = c
            if prev_c is not None and c > prev_c - req:
                c = prev_c - req
                yend[k] = sgn * slot_x[k] - c
            prev_c = c
    f = Feature('comb')
    for k, (n, (tx, ty), sx) in enumerate(zip(nets, terms, slot_x)):
        dx, dy = sx - tx, yend[k] - ty
        if abs(dx) > dy + 1e-9:
            raise ValueError(f'comb: {n} needs |dx|={abs(dx):.3f} > dy={dy:.3f}')
        if diag_last:
            pts = [(tx, ty), (tx, yend[k] - abs(dx)), (sx, yend[k])]
        else:
            pts = [(tx, ty), (sx, ty + abs(dx)), (sx, yend[k])]
        y_bus = max(yend.values())
        pts.append((sx, y_bus))
        f.tracks += polyline_tracks(merge_collinear(pts), n, layer, w)
    f.y_bus = max(yend.values())
    return f


# ---------------------------------------------------------------- length features
def bump(net, layer, x, y0, h, s=0.2, side=1, w=0.1):
    """on a vertical track at x from y0 (+y): 45 deg out by h, straight s, 45 deg back.  adds 2h(sqrt2-1)."""
    pts = [(x, y0), (x + side * h, y0 + h), (x + side * h, y0 + h + s), (x, y0 + 2 * h + s)]
    return Feature('bump', polyline_tracks(pts, net, layer, w))


def wiggle(net, layer, x, y0, add, h=0.1, side=1, w=0.1, s=0.0):
    """skew-compensation sawtooth: k small 45 deg bumps adding >= `add` mm, placed at the mismatch source"""
    per = 2 * h * (SQ2 - 1)
    k = max(1, math.ceil(add / per - 1e-9))
    pts, y = [(x, y0)], y0
    for _ in range(k):
        pts += [(x + side * h, y + h), (x, y + 2 * h)]
        y += 2 * h
    f = Feature('wiggle', polyline_tracks(merge_collinear(pts), net, layer, w))
    return f, k * per, y - y0


def trombone(net, layer, x, y0, amp, gap, count, side=1, w=0.1, flat=0.2):
    """single-ended accordion on a vertical run (+y) that obeys vertical/45 deg-only and monotone-y rules:
    `count` trapezoid bumps of amplitude `amp` (45 deg out, `flat` vertical, 45 deg back), `gap` vertical
    between bumps (>= 3*w recommended).  Each bump adds 2*amp*(sqrt2-1) mm; total height
    count*(2*amp+flat) + (count-1)*gap."""
    pts, y = [(x, y0)], y0
    for k in range(count):
        out = x + side * amp
        pts += [(out, y + amp), (out, y + amp + flat), (x, y + 2 * amp + flat)]
        y += 2 * amp + flat
        if k < count - 1:
            y += gap
            pts.append((x, y))
    f = Feature('trombone', polyline_tracks(merge_collinear(pts), net, layer, w))
    return f


def pair_meander(netP, netN, layer, x, y0, amp, gap, count, pair_pitch=0.25, w=0.1):
    """coupled diff-pair accordion: both lines meander together at constant spacing (offsets of one path)"""
    base = trombone('_', layer, x, y0, amp, gap, count, w=w)
    pts = [(base.tracks[0].x1, base.tracks[0].y1)] + [(t.x2, t.y2) for t in base.tracks]
    f = Feature('pair_meander')
    for n, d in ((netP, -pair_pitch / 2), (netN, pair_pitch / 2)):
        f.tracks += polyline_tracks(offset_polyline(pts, d), n, layer, w)
    return f


def bus_meander(nets, layer, x0, y0, amp, length, pitch=0.2, w=0.1):
    """bus-wide meander: the spine gets one trapezoid bump, every lane is a parallel offset of it"""
    h = amp
    spine = [(x0, y0), (x0, y0 + 0.5), (x0 + h, y0 + 0.5 + h), (x0 + h, y0 + 0.5 + h + length),
             (x0, y0 + 0.5 + 2 * h + length), (x0, y0 + 1.0 + 2 * h + length)]
    return bus(nets, spine, layer, pitch, w)


def pair_breakout_diag(netP, netN, ballP, ballN, direction='SE', run=1.0, pair_pitch=0.25, w=0.076,
                       w_out=0.1, layer='I1', via=(0.35, 0.15), wiggle_h=0.08, wiggle_side=-1):
    """P/N pair leaving a BGA on a 45 deg corridor: symmetric VIPs at both balls, short uncoupled legs that
    converge onto a coupled diagonal (pair_pitch apart), then a skew-compensation wiggle on the shorter member
    right after the bend.  Returns (feature, skew_before, skew_after)."""
    sx, sy = DIRS[direction]
    if abs(ballP[1] - ballN[1]) > 1e-6:
        raise ValueError('pair_breakout_diag: balls must be in the same row')
    f = Feature('pair_breakout') + via_in_pad(netP, ballP, via) + via_in_pad(netN, ballN, via)
    # Both balls drop vertically, then run 45 deg.  The ball on the trailing side (opposite to the escape
    # direction in x) drops s further so the two 45 deg lines are exactly pair_pitch apart (perpendicular).
    # That vertical drop is the mismatch source; the trailing leg comes out SHORTER, so its extra vertical is
    # lengthened to host a sawtooth wiggle that cancels the skew.
    ux, uy = sx / SQ2, sy / SQ2
    lead, trail = (ballP, ballN) if (ballP[0] - ballN[0]) * sx < 0 else (ballN, ballP)
    gap = abs(ballP[0] - ballN[0])
    s = gap - pair_pitch * SQ2
    if s < 0:
        raise ValueError('pair_breakout_diag: balls closer than the pair pitch allows')
    u = lambda p: p[0] * ux + p[1] * uy
    def legs_for(v, wig):
        out = {}
        for n, b in ((netP, ballP), (netN, ballN)):
            drop = v + (s if b is trail else 0.0)
            start = (b[0], b[1] + sy * drop)
            u_end = u((lead[0], lead[1] + sy * v)) + run
            t = u_end - u(start)
            out[n] = (b, start, (start[0] + ux * t, start[1] + uy * t))
        return out
    # skew without compensation
    base = legs_for(0.0, None)
    Lb = {n: sum(math.hypot(q[0] - p[0], q[1] - p[1]) for p, q in zip(v, v[1:])) for n, v in base.items()}
    skew0 = Lb[netP] - Lb[netN]
    trail_net = netP if trail is ballP else netN
    h = wiggle_h
    per = 2 * h * (SQ2 - 1)
    k = math.ceil(abs(skew0) / per - 1e-9) if abs(skew0) > 1e-4 else 0
    hgt = 2 * h * k
    v = max(0.0, hgt - s + 0.1)                                # room on the trailing drop for the wiggle
    legs = legs_for(v, None)
    for n, (b, start, end) in legs.items():
        if n == trail_net and k:
            y0 = b[1] + sy * 0.1
            pts = [b, (b[0], y0)]
            y = y0
            for _ in range(k):
                pts += [(b[0] + wiggle_side * h, y + sy * h), (b[0], y + sy * 2 * h)]
                y += sy * 2 * h
            pts += [start, end]
        else:
            pts = [b, start, end]
        f.tracks += polyline_tracks(merge_collinear(pts), n, layer, w)
    L = {n: f.length(n) for n in (netP, netN)}
    return f, skew0, L[netP] - L[netN]


# ---------------------------------------------------------------- checking
def check(features, obstacles=None, clr=CLR, hole_clr=0.2):
    """exact clearance check between different nets of the generated primitives and against obstacles
    [(geom_copper, net, layer)].  Returns list of violations."""
    items = []
    for f in features:
        for t in f.tracks:
            items.append((t.layer, t.net, t.geom()))
        for v in f.vias:
            for l in ('F', 'I1', 'I4', 'B'):
                items.append((l, v.net, v.geom()))
    bad = []
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i], items[j]
            if a[0] != b[0] or a[1] == b[1]:
                continue
            d = a[2].distance(b[2])
            if d < clr - 1e-6:
                bad.append((a[1], b[1], a[0], round(d, 4)))
    if obstacles:
        for l, n, g in items:
            for og, on, ol in obstacles:
                if ol == l and on != n and g.distance(og) < clr - 1e-6:
                    bad.append((n, on, l, round(g.distance(og), 4)))
    return bad
