"""Plane connections for selected parts: each SMD pad on a net that owns an inner-layer zone (GND, +3V3, ...) gets a
fan-out via (net-class size) plus a short stub, at the first exact-clean spot of a ring search around the pad.
Pads of a part that sit next to its own exposed pad on the same net (QFN/HTSSOP GND pins) get a straight stub into
the exposed pad instead (the exposed pad has its own thermal vias).

usage: kpy plane_vias.py BOARD.kicad_pcb REF[,REF...]      (needs kopt on PYTHONPATH; edits the board in place)
"""
import math
import sys

import pcbnew
import shapely

from kopt import model as M
from kopt.rules import Rules
from kopt.obstacles import Obstacles, new_items
from kopt.writer import add_routes
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

pcb, refs = pg.path(sys.argv[1]), sys.argv[2].split(',')
b = pcbnew.LoadBoard(pcb)
m = M.extract(pcb, b)
rules = Rules(m)
obs = Obstacles(m, rules)
zone_nets = {z['net'] for z in m['zones'] if z['net'] and any(not l.startswith(('F.', 'B.')) for l in z['layers'])}
layers = [L['name'] for L in m['layers']]
routes, done, skipped = {}, 0, []
F = {f['ref']: f for f in m['footprints']}
for ref in refs:
    f = F[ref]
    pads = f['pads']
    eps = [p for p in pads if p['layers'] and p['type'] == 'smd' and max(p['w'], p['h']) > 2.0 and p['net'] in zone_nets]
    for p in pads:
        if p['net'] not in zone_nets or p['type'] != 'smd' or not p['layers'] or p in eps:
            continue
        pg = shapely.Polygon(p['poly']) if p.get('poly') else shapely.Point(p['x'], p['y']).buffer(max(p['w'], p['h']) / 2)
        if any(it.net == p['net'] and it.kind in ('track', 'via', 'new') and it.layer == p['layers'][0]
               and shapely.distance(it.base, pg) <= it.r + 1e-6
               for it in obs._near(obs.by_layer.get(p['layers'][0], (None, [])), pg, 0.5)):
            continue                                  # already has its connection
        w = rules.width(p['net'])
        ep = next((e for e in eps if e['net'] == p['net'] and math.hypot(e['x'] - p['x'], e['y'] - p['y']) < 6), None)
        if ep is not None:                      # stub straight into the exposed pad
            dx, dy = ep['x'] - p['x'], ep['y'] - p['y']
            if abs(dx) >= abs(dy):
                end = (ep['x'] - math.copysign(ep['w'] / 2 - 0.2, dx), p['y'])
            else:
                end = (p['x'], ep['y'] - math.copysign(ep['h'] / 2 - 0.2, dy))
            seg = (p['layers'][0], (p['x'], p['y']), end, w)
            ok, bad = obs.check_track(seg[1], seg[2], w, p['net'], seg[0])
            if ok:
                routes.setdefault(p['net'], {'segs': [], 'vias': []})['segs'].append(seg)
                obs.add(new_items(p['net'], [seg], [], layers)); done += 1
                continue
        placed = False
        sizes = [rules.via(p['net']), (0.6, 0.3), (0.45, 0.2)]      # net-class via first, then smaller legal vias
        for d_, drill in sizes:
          if placed:
            break
          r0 = max(p['w'], p['h']) / 2 + d_ / 2 + 0.15
          for r in [r0 + 0.1 * i for i in range(0, 45)]:
            for k in range(32):
                a = 2 * math.pi * k / 32
                v = (round(p['x'] + r * math.cos(a), 4), round(p['y'] + r * math.sin(a), 4))
                seg = (p['layers'][0], (p['x'], p['y']), v, min(w, d_))
                ok1, _ = obs.check_track(seg[1], seg[2], seg[3], p['net'], seg[0])
                ok2, _ = obs.check_via(v, d_, drill, p['net'], layers)
                if ok1 and ok2:
                    routes.setdefault(p['net'], {'segs': [], 'vias': []})
                    routes[p['net']]['segs'].append(seg)
                    routes[p['net']]['vias'].append((v, d_, drill, None))
                    obs.add(new_items(p['net'], [seg], [(v, d_, drill, None)], layers))
                    placed = True; done += 1
                    break
            if placed:
                break
        if not placed:
            skipped.append(f"{ref}.{p['num']}")
add_routes(b, routes)
pg.save_board(pcbnew, pcb, b)
print('plane connections', done, 'skipped', skipped)
