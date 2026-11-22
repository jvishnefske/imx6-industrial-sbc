"""Deterministic parallel bus U19 (DRV8718, QFN-56 0.5 mm) -> J11 (FH12 36-way FPC, 0.5 mm).

usage: kpy.sh motor_bus.py PROJECT_DIR [--pocket MM] [--check-only]

The J11 pinout follows U19's perimeter order, so the bus is planar on F.Cu:
  - south group  U19 15..28 -> J11 2..15   straight down, same x
  - east group   U19 29,30,31,32(GND guard) -> J11 16..19 and 38(VM) -> 20+21, 39 -> 22, 41 -> 23, 42 -> 24:
                 out east, nested L lanes (0.5 mm pitch) down the east side, one 45 deg jog onto the pins
  - north group  U19 43..53 -> J11 25..35: out north into 0.35 mm lanes (clears the DDR decap copper north of U19),
                 east round the corner, down the east side outside the east group
Lanes k>=4 start east of a pocket next to the charge-pump pins 33..37 (flying caps go there). Corners are
45 deg chamfers; concentric lanes keep their perpendicular spacing. VM is 0.6 mm wide and covers J11 20+21.
Every segment is checked exactly (kopt.obstacles) against fixed copper and against the rest of the bus before
anything is written; the script refuses to write on any violation.
Run after `motor_board.py prep` (needs the MOT_GG* guard nets).
"""
import argparse
import os
import sys

import pcbnew

from kopt import model as M
from kopt.rules import Rules
from kopt.obstacles import Obstacles, check_new_copper
from kopt.writer import add_routes

W, WVM, C = 0.254, 0.6, 0.3          # track width, VM width, chamfer
LANE_E, LANE_N = 0.5, 0.35


def pads(fp):
    out = {}
    for p in fp.Pads():
        out.setdefault(p.GetNumber(), p)
    return out


def xy(p):
    return pcbnew.ToMM(p.GetPosition().x), pcbnew.ToMM(p.GetPosition().y)


def build(b, pocket):
    u = b.FindFootprintByReference('U19'); j = b.FindFootprintByReference('J11')
    U, J = pads(u), pads(j)
    cx, cy = xy(u)
    netname = lambda p: p.GetNetname()
    routes = {}

    def add(net, pts, w=W):
        r = routes.setdefault(net, {'segs': [], 'vias': []})
        for a, c in zip(pts, pts[1:]):
            if abs(a[0] - c[0]) + abs(a[1] - c[1]) > 1e-6:
                r['segs'].append(('F.Cu', (round(a[0], 6), round(a[1], 6)), (round(c[0], 6), round(c[1], 6)), w))

    jpad_top = xy(J['2'])[1] - 0.65
    y_end = jpad_top - 0.15
    # south group: straight
    for k in range(14):
        up, jp = U[str(15 + k)], J[str(2 + k)]
        (ux, uy), (jx, jy) = xy(up), xy(jp)
        assert abs(ux - jx) < 1e-3, (up.GetNumber(), ux, jx)
        add(netname(jp), [(ux, uy), (jx, jy)])
    e_end = xy(U['29'])[0] + 0.875 / 2
    n_end = xy(U['43'])[1] - 0.875 / 2
    XE0 = e_end + 0.3
    XP = XE0 + 3 * LANE_E + pocket
    YN0 = n_end - 0.5

    def lane_x(k):
        return XE0 + LANE_E * k if k < 4 else XP + LANE_E * (k - 4)

    def down_and_jog(x, k_pin_x, w=W):
        d = x - k_pin_x
        return [(x, y_end - d), (k_pin_x, y_end)]

    # east group
    east = [(29, 16, 0), (30, 17, 1), (31, 18, 2), (32, 19, 3), (39, 22, 6), (41, 23, 7), (42, 24, 8)]
    for upin, jpin, k in east:
        (ux, uy), (jx, jy) = xy(U[str(upin)]), xy(J[str(jpin)])
        x = lane_x(k)
        if upin == 39:      # DRAIN steps up 0.3 past its pad: room for the VCP cap's VM pad on the pin-38 track
            yy = uy - 0.3
            pts = [(ux, uy), (e_end + 0.19, uy), (e_end + 0.49, yy), (x - C, yy), (x, yy + C)]
        else:
            pts = [(ux, uy), (x - C, uy), (x, uy + C)]
        pts += down_and_jog(x, jx) + [(jx, jy)]
        add(netname(J[str(jpin)]), pts)
    # VM: pin 38 -> J11 20+21, wide lane centred between lanes 4 and 5
    (ux, uy) = xy(U['38'])
    jx = (xy(J['20'])[0] + xy(J['21'])[0]) / 2; jy = xy(J['20'])[1]
    x = lane_x(4) + LANE_E / 2
    vm = netname(J['20'])
    add(vm, [(ux, uy), (x - C, uy), (x, uy + C)], W)              # narrow until it turns down (DRAIN runs 0.5 above)
    add(vm, [(x, uy + C)] + down_and_jog(x, jx) + [(jx, jy)], WVM)
    # north group
    for i, upin in enumerate(range(43, 54)):
        k = 9 + i
        jpin = 25 + i
        (ux, uy), (jx, jy) = xy(U[str(upin)]), xy(J[str(jpin)])
        y = YN0 - LANE_N * i
        x = lane_x(k)
        pts = [(ux, uy), (ux, y + C), (ux + C, y), (x - C, y), (x, y + C)] + down_and_jog(x, jx) + [(jx, jy)]
        add(netname(J[str(jpin)]), pts)
    return routes, {'XE0': XE0, 'XP': XP, 'YN0': YN0, 'y_end': y_end, 'north_top': YN0 - LANE_N * 10}


WP = 0.15     # pocket stub width (net-class width is the default, not a DRC minimum)


def pocket_caps(b, routes):
    """Charge-pump flying caps in the pocket between the east lanes (pins 33..37), staggered columns:
    C280 (CP2H 34 / CP2L 33), C279 (CP1H 36 / CP1L 35), C281 (VCP 37 / VM, VM pad on the pin-38 track)."""
    u = b.FindFootprintByReference('U19')
    U = pads(u)
    y = {n: xy(U[str(n)])[1] for n in (33, 34, 35, 36, 37)}
    e_end = xy(U['33'])[0] + 0.875 / 2
    spec = [('C280', (e_end + 2.49, y[33] + 0.09), 34, 33),
            ('C279', (e_end + 3.49, y[35] - 0.15), 36, 35),
            ('C281', (e_end + 4.69, y[37] - 0.5 + 0.775), None, 37)]     # 0603: VM pad centred on the pin-38 track
    for ref, (cx, cy), up_pin, lo_pin in spec:
        f = b.FindFootprintByReference(ref)
        f.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(cx), pcbnew.FromMM(cy)))
        want_top = U[str(up_pin)].GetNetname() if up_pin else U['38'].GetNetname()
        for rot in (90, -90):
            f.SetOrientationDegrees(rot)
            top = min(f.Pads(), key=lambda p: p.GetPosition().y)
            if top.GetNetname() == want_top:
                break
        else:
            raise SystemExit(f'{ref}: no rotation puts {want_top} on top')
        P = sorted(f.Pads(), key=lambda p: p.GetPosition().y)
        targets = ([(up_pin, P[0])] if up_pin else []) + [(lo_pin, P[1])]
        for pin, tp in targets:
            (px, py), (tx, ty) = xy(U[str(pin)]), xy(tp)
            yr = {37: py - 0.16, 33: py + 0.2}.get(pin, py)
            pts = [(px, py)]
            if abs(yr - py) > 1e-9:
                pts += [(e_end + 0.15, py), (e_end + 0.15 + abs(yr - py), yr)]
            if pin == 37:       # VCP drops through the channel between the C279 and C281 columns
                xc = e_end + 4.0
                pts += [(xc, yr), (xc, ty), (tx, ty)]
            else:
                pts += [(tx, yr), (tx, ty)]
            r = routes.setdefault(U[str(pin)].GetNetname(), {'segs': [], 'vias': []})
            for a_, c_ in zip(pts, pts[1:]):
                if abs(a_[0] - c_[0]) + abs(a_[1] - c_[1]) > 1e-6:
                    r['segs'].append(('F.Cu', a_, c_, WP))
    return routes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('project'); ap.add_argument('--pocket', type=float, default=2.8)
    ap.add_argument('--caps', action='store_true', help='place + wire the charge-pump caps in the pocket')
    ap.add_argument('--check-only', action='store_true')
    a = ap.parse_args()
    pcb = os.path.join(a.project, 'rex.kicad_pcb')
    b = pcbnew.LoadBoard(pcb)
    routes, geo = build(b, a.pocket)
    if a.caps:
        routes = pocket_caps(b, routes)
        if a.check_only:
            raise SystemExit('--caps moves footprints; run without --check-only (it still refuses to write on violations)')
        # the model must see the caps at their new positions, with the project's net classes: save in place
        # (restoring .kicad_pro) and reload the real board
        pro = pcb[:-len('.kicad_pcb')] + '.kicad_pro'
        keep = open(pro, 'rb').read()
        backup = open(pcb, 'rb').read()
        pcbnew.SaveBoard(pcb, b, True)
        open(pro, 'wb').write(keep)
        b = pcbnew.LoadBoard(pcb)
    m = M.extract(pcb, b)
    rules = Rules(m)
    obs = Obstacles(m, rules)
    bad = check_new_copper(obs, routes, rules)
    print('bus nets', len(routes), 'segments', sum(len(r['segs']) for r in routes.values()), geo)
    if bad:
        for n, why in sorted(bad.items()):
            print('VIOLATION', n, why[:2])
        if a.caps:
            open(pcb, 'wb').write(backup)       # undo the cap moves: never leave a half-applied board
        sys.exit(1)
    print('exact clearance check: clean')
    if a.check_only:
        return
    add_routes(b, routes)
    pro = pcb[:-len('.kicad_pcb')] + '.kicad_pro'
    keep = open(pro, 'rb').read()
    pcbnew.SaveBoard(pcb, b, True)
    open(pro, 'wb').write(keep)
    print('written', pcb)


if __name__ == '__main__':
    main()
