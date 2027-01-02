"""Shared code of the DDR option generators (gen.py, gen5.py, gen6.py, gen7.py): their input files, the fixed copper
of the pre-SAT board and the clearance check against it, the distance and polyline helpers, and the numba kernel
that lists the conflicting option pairs.

Distances in mm. Fixed copper: circle (layer|'*', x, y, r_cu, r_hole, net); segment (layer, x1, y1, x2, y2, hw, net);
rectangle (layer, x0, y0, x1, y1, net). An option's segments are (layer, x1, y1, x2, y2, hw), its vias (x, y)."""
import math

import numpy as np
import satio as pg
from numba import njit

RREF = 0.30                      # reference rule: no In1 track centreline within this distance of an F.Cu DDR segment
YA, YB = 112.0, 119.6            # cut lines (inner layers) bounding the order-model gap
FY1, FY2 = 110.2, 121.0          # BGA field limits (U1 field y<FY1, U2 field y>FY2): WF inside, WO outside
BMAX = 3.0                       # max B.Cu escape length
INNER = ('I1', 'I4')
LAYER_IDS = {'B': 0, 'I1': 1, 'I4': 2, 'F': 3}


def rules(mode):
    """design rules of the v5+ generators -> (WF, WO, CL, HC, VD, VDR, FIXV): track width inside / outside the BGA
    fields, copper and hole clearance, new via pad and drill, and the size every fixed via is taken as (or None).
    mode A = the assumed capacity model (3 x 0.076 between vias on the 0.8 mm grid, 2 between 0.35 lands) as
    virtual rules; any other mode = the real JLC rules with 0.076 mm escape tracks inside the BGA fields."""
    if mode == 'A':
        return 0.076, 0.076, 0.076, 0.15, 0.26, 0.10, (0.26, 0.10)
    return 0.076, 0.09, 0.09, 0.20, 0.35, 0.15, None


def load_inputs(round4=False):
    """geo.json, nets.json and ../r3/vipok.json from the working directory -> (geo, nets, vipok).
    round4: pad, via and track coordinates rounded to 1e-4 mm (as the v6/v7 generators use them)."""
    geo = pg.read_json('geo.json')
    if round4:
        for k in ('pads', 'vias'):
            for o in geo[k]:
                o['x'], o['y'] = round(o['x'], 4), round(o['y'], 4)
        for t in geo['tracks']:
            for c in ('x1', 'y1', 'x2', 'y2'):
                t[c] = round(t[c], 4)
    return geo, pg.read_json('nets.json'), pg.read_json('../r3/vipok.json')


def r2(v): return round(v, 3)


def pseg(px, py, ax, ay, bx, by):
    """distance from point p to segment ab"""
    dx, dy = bx - ax, by - ay; l2 = dx * dx + dy * dy
    t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
    return math.hypot(px - ax - t * dx, py - ay - t * dy)


def segseg(s1, s2):
    """distance between segments s1 and s2 (0 when they cross)"""
    (ax, ay, bx, by), (cx, cy, dx, dy) = s1, s2
    def ccw(p, q, r): return (r[1] - p[1]) * (q[0] - p[0]) - (q[1] - p[1]) * (r[0] - p[0])
    a, b, c, d = (ax, ay), (bx, by), (cx, cy), (dx, dy)
    d1, d2, d3, d4 = ccw(c, d, a), ccw(c, d, b), ccw(a, b, c), ccw(a, b, d)
    if ((d1 > 0) != (d2 > 0)) and ((d3 > 0) != (d4 > 0)) and d1 * d2 < 0 and d3 * d4 < 0: return 0.0
    return min(pseg(ax, ay, cx, cy, dx, dy), pseg(bx, by, cx, cy, dx, dy), pseg(cx, cy, ax, ay, bx, by), pseg(dx, dy, ax, ay, bx, by))


def rectseg(r, s):
    """distance between rectangle r (x0, y0, x1, y1) and segment s (0 when s starts inside r)"""
    x0, y0, x1, y1 = r
    ax, ay, _, _ = s
    if x0 <= ax <= x1 and y0 <= ay <= y1: return 0.0
    edges = [(x0, y0, x1, y0), (x1, y0, x1, y1), (x1, y1, x0, y1), (x0, y1, x0, y0)]
    return min(segseg(s, e) for e in edges)


def poly(pts):
    """points rounded to 1 um, consecutive duplicates dropped"""
    out = []
    for p in pts:
        p = (r2(p[0]), r2(p[1]))
        if not out or (abs(out[-1][0] - p[0]) > 1e-6 or abs(out[-1][1] - p[1]) > 1e-6): out.append(p)
    return out


def plen(pts): return sum(math.dist(pts[i], pts[i + 1]) for i in range(len(pts) - 1))


def path45(p0, xl, y_end, monotone_up=False):
    """from p0 go 45deg to vertical line xl (moving in +y, or -y if monotone_up), then vertical to y_end"""
    x0, y0 = p0; d = abs(xl - x0); s = -1 if monotone_up else 1
    return poly([(x0, y0), (xl, y0 + s * d), (xl, y_end)])


def lines_around(x, ball_ys_below_has_ball):
    """candidate vertical escape lines near column x"""
    lines = [r2(x + c + o) for c in (-0.4, 0.4) for o in (-0.09, 0.0, 0.09)]
    if not ball_ys_below_has_ball:
        lines.append(r2(x))
    return lines


def dirs_ok(pts):
    """only vertical or 45deg, strictly progressing in +y"""
    for i in range(len(pts) - 1):
        dx, dy = pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]
        if dy <= 1e-6: return False
        if abs(dx) > 1e-6 and abs(abs(dx) - dy) > 1e-3: return False
    return True


class FixedCopper:
    """The board's fixed copper (geo.json) and the rules an option keeps to it: copper clearance cl, hole clearance
    hc, option via pad vd and drill vdr. fixv (pad, drill) replaces every fixed via's size (virtual rules)."""

    def __init__(self, geo, cl, hc, vd, vdr, fixv=None, rref=RREF):
        self.cl, self.hc, self.vd, self.vdr, self.rref = cl, hc, vd, vdr, rref
        self.circ, self.segs, self.rects = [], [], []
        for v in geo['vias']:
            if fixv:
                d, dr = fixv
            else:
                d, dr = v['d'] or 0.4, v['drill']
            self.circ.append(('*', v['x'], v['y'], d / 2, dr / 2, v['net']))
        for t in geo['tracks']:
            if t['l'] in ('B', 'I1', 'I4', 'F'):
                self.segs.append((t['l'], t['x1'], t['y1'], t['x2'], t['y2'], t['w'] / 2, t['net']))
        for p in geo['pads']:
            self._add_pad(p)

    def _add_pad(self, p):
        for lay in ('B', 'F'):
            if lay not in p['lay']: continue
            if p['ref'] in ('U1', 'U2'):
                self.circ.append((lay, p['x'], p['y'], 0.175, 0.0, p['net']))
            else:
                self.rects.append((lay, p['x'] - p['w'] / 2, p['y'] - p['h'] / 2, p['x'] + p['w'] / 2, p['y'] + p['h'] / 2, p['net']))
        if p['drill'] > 0:
            self.circ.append(('*', p['x'], p['y'], max(p['w'], p['h']) / 2, p['drill'] / 2, p['net']))

    # ---- one option segment (layer, x1, y1, x2, y2, hw) of net `net` against the fixed copper of other nets ----
    def _seg_circ_ok(self, net, seg, box):
        l, x1, y1, x2, y2, hw = seg
        bx0, bx1, by0, by1 = box
        for (cl, cx, cy, rc, rh, cn) in self.circ:
            if cn == net or not (bx0 < cx < bx1 and by0 < cy < by1): continue
            if cl != '*' and cl != l: continue
            need = hw + max(rc + self.cl, (rh + self.hc) if rh > 0 else 0)
            if pseg(cx, cy, x1, y1, x2, y2) < need - 1e-6: return False
        return True

    def _seg_segs_ok(self, net, seg):
        l, x1, y1, x2, y2, hw = seg
        for (sl, sx1, sy1, sx2, sy2, shw, sn) in self.segs:
            if l == 'F' and sl == 'I1' and segseg((x1, y1, x2, y2), (sx1, sy1, sx2, sy2)) < self.rref - 1e-6: return False
            if sn == net or sl != l: continue
            if segseg((x1, y1, x2, y2), (sx1, sy1, sx2, sy2)) < hw + shw + self.cl - 1e-6: return False
        return True

    def _seg_rects_ok(self, net, seg, box):
        l, x1, y1, x2, y2, hw = seg
        bx0, bx1, by0, by1 = box
        for (rl, a, b_, c, d, rn) in self.rects:
            if rl != l or rn == net or c < bx0 or a > bx1 or d < by0 or b_ > by1: continue
            if rectseg((a, b_, c, d), (x1, y1, x2, y2)) < hw + self.cl - 1e-6: return False
        return True

    def _seg_ok(self, net, seg):
        _, x1, y1, x2, y2, _ = seg
        box = (min(x1, x2) - 1, max(x1, x2) + 1, min(y1, y2) - 1, max(y1, y2) + 1)
        return self._seg_circ_ok(net, seg, box) and self._seg_segs_ok(net, seg) and self._seg_rects_ok(net, seg, box)

    # ---- one option via (x, y) of net `net` ----
    def _via_circ_ok(self, net, vx, vy):
        cl, hc, vd, vdr = self.cl, self.hc, self.vd, self.vdr
        for (_, cx, cy, rc, rh, cn) in self.circ:
            if cn == net or abs(cx - vx) > 1.5 or abs(cy - vy) > 1.5: continue
            hole = max(rh + hc + vd / 2, rh + vdr / 2 + 0.1) if rh > 0 else 0
            if math.hypot(cx - vx, cy - vy) < max(vd / 2 + rc + cl, vdr / 2 + rc + hc, hole) - 1e-6: return False
        return True

    def _via_segs_ok(self, net, vx, vy):
        need = max(self.vd / 2 + self.cl, self.vdr / 2 + self.hc)
        for (_, sx1, sy1, sx2, sy2, shw, sn) in self.segs:
            if sn != net and pseg(vx, vy, sx1, sy1, sx2, sy2) < shw + need - 1e-6: return False
        return True

    def _via_rects_ok(self, net, vx, vy):
        need = max(self.vd / 2 + self.cl, self.vdr / 2 + self.hc)
        for (_, a, b_, c, d, rn) in self.rects:
            if rn != net and math.hypot(max(a - vx, 0, vx - c), max(b_ - vy, 0, vy - d)) < need - 1e-6: return False
        return True

    def _via_ok(self, net, vx, vy):
        return self._via_circ_ok(net, vx, vy) and self._via_segs_ok(net, vx, vy) and self._via_rects_ok(net, vx, vy)

    def ok(self, net, osegs, ovias):
        """option primitives vs fixed copper of OTHER nets (an F.Cu segment also keeps rref from every In1 track)"""
        return (all(self._seg_ok(net, s) for s in osegs)
                and all(self._via_ok(net, vx, vy) for (vx, vy) in ovias))


@njit(cache=True)
def _pseg(px, py, ax, ay, bx, by):
    dx = bx - ax; dy = by - ay; l2 = dx * dx + dy * dy
    t = 0.0
    if l2 > 0:
        t = ((px - ax) * dx + (py - ay) * dy) / l2
        t = min(1.0, max(0.0, t))
    ex = px - ax - t * dx; ey = py - ay - t * dy
    return math.hypot(ex, ey)


@njit(cache=True)
def _cross(ax, ay, bx, by, cx, cy, dx, dy):
    d1 = (dx - cx) * (ay - cy) - (dy - cy) * (ax - cx)
    d2 = (dx - cx) * (by - cy) - (dy - cy) * (bx - cx)
    d3 = (bx - ax) * (cy - ay) - (by - ay) * (cx - ax)
    d4 = (bx - ax) * (dy - ay) - (by - ay) * (dx - ax)
    return d1 * d2 < 0 and d3 * d4 < 0


@njit(cache=True)
def _segs_conflict(seg, a, b, cl, rref):
    """segment rows a and b (of two different nets) too close: on one layer within both half widths + cl; an F.Cu
    (id 3) and an In1 (id 1) segment within rref of each other's centreline; other layer pairs never"""
    la, ax, ay, bx, by, hwa = seg[a]
    lb, cx, cy, dx, dy, hwb = seg[b]
    if lb == la:
        need = hwa + hwb + cl
    elif (la == 3 and lb == 1) or (la == 1 and lb == 3):
        need = rref
    else:
        return False
    if min(cx, dx) > max(ax, bx) + need or max(cx, dx) < min(ax, bx) - need or min(cy, dy) > max(ay, by) + need or max(cy, dy) < min(ay, by) - need:
        return False
    if _cross(ax, ay, bx, by, cx, cy, dx, dy):
        return True
    d = min(min(_pseg(ax, ay, cx, cy, dx, dy), _pseg(bx, by, cx, cy, dx, dy)), min(_pseg(cx, cy, ax, ay, bx, by), _pseg(dx, dy, ax, ay, bx, by)))
    return d < need - 1e-6


@njit(cache=True)
def _via_pairs(seg, sid, via, vid, netid, cl, hc, vd, vdr):
    """(via option, other option) pairs: a via too close to another net's segment or via"""
    out = []
    n = seg.shape[0]; m = via.shape[0]
    seg_need = max(vd / 2 + cl, vdr / 2 + hc)
    via_need = max(vd + cl, vdr / 2 + hc + vd / 2)
    for a in range(m):
        ia = vid[a]; vx = via[a, 0]; vy = via[a, 1]
        for b in range(n):
            if netid[ia] != netid[sid[b]] and _pseg(vx, vy, seg[b, 1], seg[b, 2], seg[b, 3], seg[b, 4]) < seg[b, 5] + seg_need - 1e-6:
                out.append((ia, sid[b]))
        for b in range(a + 1, m):
            if netid[ia] != netid[vid[b]] and math.hypot(vx - via[b, 0], vy - via[b, 1]) < via_need - 1e-6:
                out.append((ia, vid[b]))
    return out


@njit(cache=True)
def conflicts(seg, sid, via, vid, netid, cl, hc, vd, vdr, rref):
    """pairs (option a, option b) of different nets whose copper is too close. seg rows (layer id, x1, y1, x2, y2,
    hw) with layer ids B 0, I1 1, I4 2, F 3 and sid[row] = option; via rows (x, y) with vid[row] = option;
    netid[option] = net index."""
    out = []
    n = seg.shape[0]
    for a in range(n):
        for b in range(a + 1, n):
            if netid[sid[a]] != netid[sid[b]] and _segs_conflict(seg, a, b, cl, rref):
                out.append((sid[a], sid[b]))
    out.extend(_via_pairs(seg, sid, via, vid, netid, cl, hc, vd, vdr))
    return out


def option_conflicts(opts, nets, cl, hc, vd, vdr, rref=RREF):
    """sorted (i, j), i < j: options i and j of different nets whose copper conflicts (conflicts() on the flattened
    segments and vias of opts; nets gives the net order)"""
    seg = []; sid = []; via = []; vid = []
    for i, o in enumerate(opts):
        for s in o['segs']:
            seg.append((LAYER_IDS[s[0]], s[1], s[2], s[3], s[4], s[5])); sid.append(i)
        for v in o['vias']:
            via.append(v); vid.append(i)
    order = list(nets)
    pairs = conflicts(np.array(seg, dtype=np.float64), np.array(sid, dtype=np.int64),
                      np.array(via if via else np.zeros((0, 2)), dtype=np.float64), np.array(vid, dtype=np.int64),
                      np.array([order.index(o['net']) for o in opts], dtype=np.int64), cl, hc, vd, vdr, rref)
    return sorted({(min(a, b), max(a, b)) for a, b in pairs})
