#!/usr/bin/env python3
"""Rotation / origin correction between our footprints and JLC's (EasyEDA) footprints, for the CPL.

JLC places the EasyEDA footprint of the LCSC part with its origin on "Mid X/Mid Y", turned "Rotation" degrees
counter-clockwise (top view). KiCad library footprints often have another zero orientation (pin 1 elsewhere) or
another origin (connectors anchored on pin 1 or on the board edge), so KiCad's raw position file puts those parts
rotated or shifted in JLC's preview and on the machine.

fit(ours, ee): both are pad lists [(number, x, y)] in footprint-local KiCad coordinates (mm, y down). Returns a Fit:
our footprint = the EasyEDA one turned `delta` degrees CCW (top view) and moved so that the EasyEDA origin sits at
`t` in our footprint. For each of the four turns, every numbered pad pair and the two bounding-box centres propose a
shift; a proposal is scored by (pads whose same-numbered partner lands within TOL, pads with any partner within TOL,
-rms). Pin numbers therefore decide the turn where the two libraries number alike, and geometry decides where they
do not (shield / mounting pads, switches). `ambiguous` is set when another turn scores the same number/geometry
counts (a part that really is symmetric, or one whose pin 1 cannot be told): look at those in JLC's preview.
"""
import math, re
from collections import namedtuple
from pathlib import Path

TOL = 0.8  # mm; the libraries differ by up to ~0.55 mm in pad centre on the same land pattern. Fine-pitch and small
# parts get 0.45 x the smallest distance between two differently numbered pads instead, so a neighbour never counts.
FP = re.compile(r'\n\t\(footprint "([^"]+)"(.*?)\n\t\)', re.S)
NUM = r'(-?(?:\d+(?:\.\d*)?|\.\d+))(?=[\s)])'      # a KiCad decimal, e.g. -1.27 / 0 / .5
PAD = re.compile(r'\(pad "?([^"\s)]*)"? (\w+) \w+\s*\(at ' + NUM + ' ' + NUM)
Fit = namedtuple('Fit', 'delta t rms numbered matched n_ours n_ee ambiguous')


def pads(txt):
    """[(number, x, y)] of the numbered copper pads of a footprint block / .kicad_mod text."""
    return [(n, float(x), float(y)) for n, kind, x, y in PAD.findall(txt) if n and kind != 'np_thru_hole']


def board_footprints(board_txt):
    """{ref: (library id, pad list)} for every footprint on the board."""
    out = {}
    for m in FP.finditer(board_txt):
        ref = re.search(r'\(property "Reference" "([^"]+)"', m.group(2))
        if ref:
            out[ref.group(1)] = (m.group(1), pads(m.group(2)))
    return out


def ccw(x, y, deg):
    """Turn (x, y) counter-clockwise as seen on screen (KiCad coordinates have y down)."""
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return (x * c + y * s, -x * s + y * c)


def _bbox_centre(P):
    return ((min(p[1] for p in P) + max(p[1] for p in P)) / 2, (min(p[2] for p in P) + max(p[2] for p in P)) / 2)


def _tol(P):
    d = [math.hypot(a[1] - b[1], a[2] - b[2]) for i, a in enumerate(P) for b in P[:i] if a[0] != b[0]]
    return min([TOL] + [0.45 * x for x in d if x > 1e-3])


def _score(ours, R, t, tol):
    numbered = matched = 0
    sq, pairs = 0.0, []
    for n, x, y in R:
        x, y = x + t[0], y + t[1]
        same = [(math.hypot(x - a, y - b), a, b) for m, a, b in ours if m == n]
        anyp = min((math.hypot(x - a, y - b), a, b) for m, a, b in ours)
        best = min(same) if same and min(same)[0] <= tol else None
        if best:
            numbered += 1
        elif anyp[0] <= tol:
            best = anyp
        if best:
            matched += 1
            sq += best[0] ** 2
            pairs.append((best[1] - (x - t[0]), best[2] - (y - t[1])))
    return numbered, matched, math.sqrt(sq / matched) if matched else 9e9, pairs


def fit(ours, ee):
    cands = []
    tol = _tol(ours)
    co = _bbox_centre(ours)
    for d in (0, 90, 180, 270):
        R = [(n,) + ccw(x, y, d) for n, x, y in ee]
        ce = _bbox_centre(R)
        shifts = {(round(co[0] - ce[0], 3), round(co[1] - ce[1], 3))}
        shifts |= {(round(a - x, 3), round(b - y, 3)) for n, x, y in R for m, a, b in ours if m == n}
        best = None
        for t in shifts:
            numbered, matched, rms, pairs = _score(ours, R, t, tol)
            key = (numbered, matched, -rms)
            if best is None or key > best[0]:
                best = (key, pairs)
        (numbered, matched, _), pairs = best
        t = (sum(p[0] for p in pairs) / len(pairs), sum(p[1] for p in pairs) / len(pairs)) if pairs else (0.0, 0.0)
        numbered, matched, rms, _ = _score(ours, R, t, tol)
        cands.append((numbered, matched, -rms, -d, t))
    cands.sort(reverse=True)
    numbered, matched, nrms, nd, t = cands[0]
    amb = len(cands) > 1 and cands[1][:2] == (numbered, matched)
    return Fit(-nd, t, -nrms, numbered, matched, len(ours), len(ee), amb)


def easyeda_pads(path):
    return pads(Path(path).read_text())
