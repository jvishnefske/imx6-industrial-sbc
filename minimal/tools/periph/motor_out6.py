"""Deterministic planar fan-out U19 (DRV8906-Q1, HTSSOP-24, rot 0) -> J11 (Pico-Lock 6, south of U19, rot 0).

J11 pins W->E = OUT1 OUT5 OUT6 OUT4 OUT3 OUT2 = U19's perimeter order, so the six outputs are nested L lanes on
F.Cu with no crossing: left side OUT1 (pin 2, outermost) .. OUT4 (pin 11, innermost) leave west and step down and
east under the chip; right side OUT3 (pin 14, inner) and OUT2 (pin 23, outer) leave east and step down and west.
Lanes stand off from the pin rows by a via column, so the enclosed pins (VDD / SPI / nSLEEP / nFAULT left,
VM / nSCS / SCLK right) can drop to inner layers. Exact clearance check before writing (refuses on violation).

usage: kpy motor_out6.py BOARD.kicad_pcb [--width 0.4] [--pitch 0.75] [--via-col 2.4]
"""
import argparse
import sys

import pcbnew

from kopt import model as M
from kopt.rules import Rules
from kopt.obstacles import Obstacles, check_new_copper
from kopt.writer import add_routes
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

ap = argparse.ArgumentParser()
ap.add_argument('pcb'); ap.add_argument('--width', type=float, default=0.4)
ap.add_argument('--pitch', type=float, default=0.75); ap.add_argument('--via-col', type=float, default=2.4)
a = ap.parse_args()
PCB = pg.path(a.pcb)
b = pcbnew.LoadBoard(PCB)
mm = pcbnew.ToMM


def pads(ref):
    f = b.FindFootprintByReference(ref)
    return {p.GetNumber(): (mm(p.GetPosition().x), mm(p.GetPosition().y), mm(p.GetSize(pcbnew.F_Cu).x),
                            mm(p.GetSize(pcbnew.F_Cu).y), p.GetNetname()) for p in f.Pads()}


U, J = pads('U19'), pads('J11')
W, P = a.width, a.pitch
C = 0.3                                              # 45 deg chamfer
xl_pad = min(v[0] for k, v in U.items() if k.isdigit() and int(k) <= 12)
xr_pad = max(v[0] for k, v in U.items() if k.isdigit() and 13 <= int(k) <= 24)
padlen = max(U['2'][2], U['2'][3])
xl_end, xr_end = xl_pad - padlen / 2, xr_pad + padlen / 2
_u19 = b.FindFootprintByReference('U19')
# below every U19 pad incl. the exposed pad (several pads share number 25, so use the real pad list, not the dict)
y_bot = max(mm(q.GetBoundingBox().GetBottom()) for q in _u19.Pads()) + 0.15 + W / 2 + 0.05
j_top = min(v[1] - v[3] / 2 for k, v in J.items() if k.isdigit()) - 0.25           # above the J11 pads

routes = {}


def add(net, pts):
    r = routes.setdefault(net, {'segs': [], 'vias': []})
    for p, q in zip(pts, pts[1:]):
        if abs(p[0] - q[0]) + abs(p[1] - q[1]) > 1e-6:
            r['segs'].append(('F.Cu', (round(p[0], 6), round(p[1], 6)), (round(q[0], 6), round(q[1], 6)), W))


# left: innermost first (pin 11 OUT4 -> J4, pin 10 OUT6 -> J3, pin 3 OUT5 -> J2, pin 2 OUT1 -> J1)
left = [('11', '4'), ('10', '3'), ('3', '2'), ('2', '1')]
right = [('14', '5'), ('23', '6')]
for i, (up, jp) in enumerate(left):
    ux, uy = U[up][0], U[up][1]
    jx, jy = J[jp][0], J[jp][1]
    x = xl_end - a.via_col - P * i                    # lane (west of the via column)
    y = y_bot + P * i                                 # turn east under the chip
    assert y + C < j_top, f'not enough room under U19 for lane {i} (y {y:.2f} vs J11 top {j_top:.2f})'
    add(U[up][4], [(ux, uy), (x + C, uy), (x, uy + C), (x, y - C), (x + C, y), (jx - C, y), (jx, y + C), (jx, jy)])
for i, (up, jp) in enumerate(right):
    ux, uy = U[up][0], U[up][1]
    jx, jy = J[jp][0], J[jp][1]
    x = xr_end + (0.45 if i == 0 else a.via_col + P)  # OUT3 hugs the pins below the VM/SPI column; OUT2 outside it
    y = y_bot + P * i
    assert y + C < j_top, f'not enough room under U19 for right lane {i}'
    add(U[up][4], [(ux, uy), (x - C, uy), (x, uy + C), (x, y - C), (x - C, y), (jx + C, y), (jx, y + C), (jx, jy)])
m = M.extract(a.pcb, b)
rules = Rules(m)
bad = check_new_copper(Obstacles(m, rules), routes, rules)
if bad:
    for n, why in sorted(bad.items()):
        print('VIOLATION', n, why[:2])
    sys.exit(1)
add_routes(b, routes)
pg.save_board(pcbnew, PCB, b)
print('outputs routed planar on F.Cu:', len(routes), 'nets,', sum(len(r['segs']) for r in routes.values()), 'segments; exact check clean')
