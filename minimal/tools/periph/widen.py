"""Widen routed tracks of selected nets as far as exact clearance allows (current capacity), longest first.
Segments that touch a pad keep their width (they leave fine-pitch pins at the net-class width).

usage: kpy widen.py BOARD.kicad_pcb NET_REGEX W1,W2,...      (widths tried in this order; edits in place)
"""
import re
import sys

import pcbnew
import shapely

from kopt import model as M
from kopt.rules import Rules
from kopt.obstacles import Obstacles, TOL
from kopt.config import net_match
import os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..'))
import pathguard as pg

pcb, rx, widths = pg.path(sys.argv[1]), re.compile(sys.argv[2]), [float(x) for x in sys.argv[3].split(',')]
b = pcbnew.LoadBoard(pcb)
m = M.extract(pcb, b)
rules = Rules(m)
sel = lambda n: net_match(rx, n)
obs = Obstacles(m, rules, rip=lambda kind, it: kind == 'track' and sel(it['net']))
pads = [shapely.Polygon(p['poly']) for f in m['footprints'] for p in f['pads'] if p.get('poly') and sel(p['net'])]
ptree = shapely.STRtree(pads)
segs = [t for t in m['tracks'] if sel(t['net']) and 'mid' not in t]
cur = {t['uuid']: t['w'] for t in segs}
geo = {t['uuid']: shapely.LineString([t['a'], t['b']]) for t in segs}


def ok(t, w):
    g = geo[t['uuid']]
    good, _ = obs.check_track(tuple(t['a']), tuple(t['b']), w, t['net'], t['layer'])
    if not good:
        return False
    for u in segs:
        if u['net'] == t['net'] or u['layer'] != t['layer']:
            continue
        if shapely.distance(g, geo[u['uuid']]) - w / 2 - cur[u['uuid']] / 2 < rules.clearance(t['net'], u['net']) - TOL:
            return False
    return True


changed = 0
for t in sorted(segs, key=lambda t: -geo[t['uuid']].length):
    if len(ptree.query(geo[t['uuid']], predicate='intersects')):
        continue                                   # pin exit: keep the class width
    for w in widths:
        if w <= cur[t['uuid']] + 1e-9:
            break
        if ok(t, w):
            cur[t['uuid']] = w; changed += 1
            break
for tr in b.GetTracks():
    u = tr.m_Uuid.AsString()
    if u in cur and abs(pcbnew.ToMM(tr.GetWidth()) - cur[u]) > 1e-9:
        tr.SetWidth(pcbnew.FromMM(cur[u]))
pg.save_board(pcbnew, pcb, b)
hist = {}
for w in cur.values():
    hist[w] = hist.get(w, 0) + 1
print('widened', changed, 'of', len(segs), 'segments; widths', dict(sorted(hist.items())))
