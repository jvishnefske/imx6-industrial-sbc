"""Shared set-up of the CP-SAT DDR solvers (solve5.py, solve7.py, solve7v.py): the common command-line options, the
options file and nets.json, the options dropped for lateral excursion, the per-net option lists and the greedy
trivial-first router (--greedy). Imports no CP-SAT itself: new_model takes the cp_model module."""
import argparse
import collections
import sys

import satio as pg

GAPV = [(104.6, 112.3), (98.9, 113.3), (107.0, 116.4), (100.4, 118.5), (107.4, 119.0)]   # gap vias (x, y)
S = 100            # 0.01 mm units
LANE0 = ['D0', 'D1', 'D2', 'D3', 'D4', 'D5', 'D6', 'D7', 'DQM0', 'DQS0_P', 'DQS0_N']
LANE1 = ['D8', 'D9', 'D10', 'D11', 'D12', 'D13', 'D14', 'D15', 'DQM1', 'DQS1_P', 'DQS1_N']
PAIRS = [('DQS0_P', 'DQS0_N'), ('DQS1_P', 'DQS1_N'), ('CLK1_P', 'CLK1_N')]
MAX_LATERAL = 2.0  # mm: an option may leave the x span of its net's two balls by at most this much


def short(n): return n.replace('DRAM_', '')


def parser():
    """argument parser with the options every solver takes; a solver adds its own before parse_args()"""
    ap = argparse.ArgumentParser()
    ap.add_argument('--lanes', default='strict')       # strict: whole lane on one layer; relaxed: any layer
    ap.add_argument('--time', type=float, default=120)
    ap.add_argument('--out', default='sol.json')
    ap.add_argument('--pitch', type=float, default=0.18)
    ap.add_argument('--greedy', action='store_true')
    ap.add_argument('--opts', default='opts.json')
    ap.add_argument('--cv', type=float, default=0.35)   # gap-via centre to track centre
    return ap


def x_range(o):
    """x extent of an option's segments and vias"""
    xs = [v for s in o['segs'] for v in (s[1], s[3])] + [v[0] for v in o['vias']]
    return min(xs), max(xs)


def lateral_drops(opts, nets):
    """indices of the options that leave their net's ball x span by more than MAX_LATERAL"""
    drop = set()
    for k, o in enumerate(opts):
        x1, x2 = nets[o['net']]['U1'][1], nets[o['net']]['U2'][1]
        lo, hi = x_range(o)
        if lo < min(x1, x2) - MAX_LATERAL - 1e-6 or hi > max(x1, x2) + MAX_LATERAL + 1e-6: drop.add(k)
    return drop


def _ordered(chosen, layer, xa, xb, pitch):
    """a net at (xa, xb) on layer keeps the order and the pitch to every chosen net on that layer"""
    for (l2, xa2, xb2) in chosen.values():
        if l2 == layer and ((xa - xa2) * (xb - xb2) <= 0 or abs(xa - xa2) < pitch - 1e-6 or abs(xb - xb2) < pitch - 1e-6):
            return False
    return True


class Setup:
    """The solver's inputs from the parsed options args (args.opts, args.pitch): opts, conf, ya, yb, nets (names in
    nets.json order), drop (option indices that may not be chosen), by[(net, 'U1'|'U2')] (the other option
    indices), confs[k] (options conflicting with k), nid (short name -> index in nets), p (pitch in 0.01 mm), h (gap
    height)."""

    def __init__(self, args, nets_path='nets.json'):
        data = pg.read_json(args.opts)
        self.opts, self.conf, self.ya, self.yb = data['opts'], data['conf'], data['YA'], data['YB']
        ni = pg.read_json(nets_path)
        self.drop = lateral_drops(self.opts, ni)
        print('options dropped for lateral excursion >2 mm:', len(self.drop), 'of', len(self.opts))
        self.nets = list(ni)
        self.pitch = args.pitch
        self.p = round(args.pitch * S)
        self.h = self.yb - self.ya
        self.nid = {short(n): i for i, n in enumerate(self.nets)}
        self.by = collections.defaultdict(list)
        for k, o in enumerate(self.opts):
            if k not in self.drop: self.by[(o['net'], o['side'])].append(k)
        self.confs = collections.defaultdict(set)
        for a, b in self.conf: self.confs[a].add(b); self.confs[b].add(a)

    def reach_ok(self, xa, xb):
        return abs(xa - xb) <= self.h - 0.2

    def _pairs(self, n):
        """(cost, U1 option, U2 option) for the net's same-layer option pairs that can reach each other"""
        opts = self.opts
        return [(abs(opts[k1]['xA'] - opts[k2]['xB']) + opts[k1]['blen'] + opts[k2]['blen'], k1, k2)
                for k1 in self.by[(n, 'U1')] for k2 in self.by[(n, 'U2')]
                if opts[k1]['layer'] == opts[k2]['layer'] and self.reach_ok(opts[k1]['xA'], opts[k2]['xB'])]

    def greedy(self):
        """route nets one by one, cheapest first, no SAT -> {net: (layer, xA, xB)}"""
        opts = self.opts
        chosen = {}
        taken = set()
        # trivial-first: nets whose best option pair is short and straight
        cands = sorted((min((c for c, _, _ in self._pairs(n)), default=1e9), n) for n in self.nets)
        for _, n in cands:
            for _, k1, k2 in sorted(self._pairs(n)):
                if self.confs[k1] & taken or self.confs[k2] & taken: continue
                layer, xa, xb = opts[k1]['layer'], opts[k1]['xA'], opts[k2]['xB']
                if not _ordered(chosen, layer, xa, xb, self.pitch): continue
                chosen[n] = (layer, xa, xb); taken |= {k1, k2}; break
        return chosen

    def report_greedy(self):
        ch = self.greedy()
        print('greedy (trivial-first, no lookahead): routed', len(ch), 'of', len(self.nets))
        print('  ', sorted(short(n) for n in ch))


def new_model(cp_model, setup_):
    """a CP-SAT model (cp_model: ortools.sat.python.cp_model) with one choice per option of setup_, the dropped
    options fixed to 0, and one 'routed' flag per net -> (model, option vars, {net: routed var})"""
    m = cp_model.CpModel()
    x = [m.NewBoolVar(f'o{k}') for k in range(len(setup_.opts))]
    for k in setup_.drop: m.Add(x[k] == 0)
    routed = {n: m.NewBoolVar('R_' + short(n)) for n in setup_.nets}
    return m, x, routed


def setup(args):
    """Setup(args); with --greedy, print the greedy routing and exit instead"""
    inputs = Setup(args)
    if args.greedy:
        inputs.report_greedy()
        sys.exit()
    return inputs
