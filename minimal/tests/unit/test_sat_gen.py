"""tools/sat/gen.py, gen5.py, gen6.py and gen7.py (shared code in satgen.py): the per-net end options they generate
from the pre-SAT board geometry (tools/sat/data) and the conflict pairs between options of different nets.

numba is the stand-in from fakes/ (njit runs the plain function), so the conflict kernel runs as python."""
import json
import math
import shutil

import numpy as np
import pytest

from toolharness import MINIMAL, read_json, write_json

DATA = MINIMAL / 'tools' / 'sat' / 'data'
DDR_DATA = ('DRAM_D', 'DRAM_DQM', 'DRAM_DQS', 'DRAM_CLK')
TWO = ['DRAM_D3', 'DRAM_D10']                    # two data nets: small enough to generate in seconds
ADDR = ['DRAM_A14', 'DRAM_D6']                  # an address net (F.Cu allowed with FLAYER) and a data net


@pytest.fixture
def satgen(monkeypatch):
    """tools/sat/satgen.py, imported the way the generators import it (their directory on sys.path)"""
    monkeypatch.syspath_prepend(str(MINIMAL / 'tools' / 'sat'))
    import satgen as module
    return module


@pytest.fixture
def workdir(tmp_path, monkeypatch):
    """a pipeline scratch dir: sat/{geo,nets}.json and r3/vipok.json, cwd = sat/, nets = the given subset"""
    def make(nets):
        sat = tmp_path / 'sat'
        (tmp_path / 'r3').mkdir()
        sat.mkdir()
        shutil.copy(DATA / 'geo.json', sat / 'geo.json')
        shutil.copy(DATA / 'vipok.json', tmp_path / 'r3' / 'vipok.json')
        allnets = read_json(DATA / 'nets.json')
        write_json(sat / 'nets.json', {n: allnets[n] for n in nets})
        monkeypatch.chdir(sat)
        return sat
    return make


def check_options(data, nets, fixed_ok, layers):
    """every net has options at both ends; each keeps the generator's rules; conflicts pair different nets"""
    opts = data['opts']
    assert {(o['net'], o['side']) for o in opts} == {(n, s) for n in nets for s in ('U1', 'U2')}
    for o in opts:
        assert len(o['vias']) <= 2
        assert o['layer'] in layers
        assert {s[0] for s in o['segs']} <= set(layers) | {'B'}
        assert fixed_ok(o['net'], [tuple(s) for s in o['segs']], [tuple(v) for v in o['vias']])
    assert data['conf'], 'two nets under one BGA always have some conflicting options'
    for a, b in data['conf']:
        assert a < b
        assert opts[a]['net'] != opts[b]['net']
    assert (data['YA'], data['YB']) == (112.0, 119.6)


def test_v4_generator_writes_options_and_conflicts(workdir, run_tool, capsys):
    workdir(TWO)
    g = run_tool('tools/sat/gen.py', '2')
    data = read_json('opts.json')
    check_options(data, TWO, g['fixed_ok'], ('I1', 'I4'))
    out = capsys.readouterr().out
    assert 'nets/sides with no legal option: []' in out
    assert f"options {len(data['opts'])} conflict pairs {len(data['conf'])}" in out


def test_v4_generator_keeps_more_options_per_group_with_a_larger_k(workdir, run_tool):
    workdir(TWO)
    run_tool('tools/sat/gen.py', '2')
    k2 = len(read_json('opts.json')['opts'])
    run_tool('tools/sat/gen.py', '3')
    assert len(read_json('opts.json')['opts']) > k2


@pytest.mark.parametrize('script', ['gen5.py', 'gen6.py'])
@pytest.mark.parametrize('mode', ['A', 'B'])
def test_v5_v6_generators_in_both_rule_modes(workdir, run_tool, script, mode):
    workdir(TWO)
    g = run_tool('tools/sat/' + script, mode, '2', 'o.json')
    data = read_json('o.json')
    assert data['mode'] == mode
    check_options(data, TWO, g['fixed_ok'], ('I1', 'I4'))
    for o in data['opts']:                       # v5 rules: vertical or 45 deg only
        for (_, x1, y1, x2, y2, _) in o['segs']:
            dx, dy = abs(x2 - x1), abs(y2 - y1)
            assert dx < 1e-6 or abs(dx - dy) < 1e-3


def test_v7_generator_without_flayer_matches_v6(workdir, run_tool):
    workdir(TWO)
    run_tool('tools/sat/gen6.py', 'B', '2', 'o6.json')
    run_tool('tools/sat/gen7.py', 'B', '2', 'o7.json')
    o6, o7 = read_json('o6.json'), read_json('o7.json')
    assert o6 == o7


def test_v7_generator_with_flayer_adds_f_cu_options_for_address_nets_only(workdir, run_tool, monkeypatch):
    workdir(ADDR)
    monkeypatch.setenv('FLAYER', '1')
    g = run_tool('tools/sat/gen7.py', 'B', '2', 'o.json')
    data = read_json('o.json')
    check_options(data, ADDR, g['fixed_ok'], ('I1', 'I4', 'F'))
    f_nets = {o['net'] for o in data['opts'] if o['layer'] == 'F'}
    assert f_nets == {'DRAM_A14'}
    assert not any(n.startswith(DDR_DATA) for n in f_nets)


# ---------------- satgen helpers ----------------

def test_distance_helpers(satgen):
    assert satgen.pseg(0, 1, -1, 0, 1, 0) == pytest.approx(1.0)
    assert satgen.pseg(3, 4, 0, 0, 0, 0) == pytest.approx(5.0)          # zero-length segment
    assert satgen.pseg(2, 1, -1, 0, 1, 0) == pytest.approx(math.sqrt(2))  # past the end
    assert satgen.segseg((0, -1, 0, 1), (-1, 0, 1, 0)) == 0.0            # crossing
    assert satgen.segseg((0, 0, 0, 1), (2, 0, 2, 1)) == pytest.approx(2.0)
    assert satgen.rectseg((0, 0, 1, 1), (0.5, 0.5, 5, 5)) == 0.0         # starts inside
    assert satgen.rectseg((0, 0, 1, 1), (3, 0, 3, 1)) == pytest.approx(2.0)


def test_polyline_helpers(satgen):
    assert satgen.r2(1.23456) == 1.235
    assert satgen.poly([(0, 0), (0.0001, 0.0002), (1, 1)]) == [(0, 0), (1, 1)]
    assert satgen.plen([(0, 0), (3, 4), (3, 5)]) == pytest.approx(6.0)
    assert satgen.path45((0, 0), 1, 5) == [(0, 0), (1, 1), (1, 5)]
    assert satgen.path45((0, 0), -1, -5, monotone_up=True) == [(0, 0), (-1, -1), (-1, -5)]
    assert satgen.lines_around(10, True) == [9.51, 9.6, 9.69, 10.31, 10.4, 10.49]
    assert satgen.lines_around(10, False)[-1] == 10
    assert satgen.dirs_ok([(0, 0), (0, 1), (1, 2)])
    assert not satgen.dirs_ok([(0, 0), (1, 0)])            # horizontal
    assert not satgen.dirs_ok([(0, 0), (0.5, 1)])          # neither vertical nor 45 deg
    assert not satgen.dirs_ok([(0, 1), (0, 0)])            # backwards in y


def test_load_inputs_rounds_coordinates_for_v6(workdir, satgen):
    workdir(['DRAM_D3'])
    geo = read_json('geo.json')
    geo['pads'][0]['x'] = 1.234567
    geo['tracks'][0]['y2'] = 7.654321
    write_json('geo.json', geo)
    geo2, nets, vipok = satgen.load_inputs(round4=True)
    assert geo2['pads'][0]['x'] == 1.2346
    assert geo2['tracks'][0]['y2'] == 7.6543
    assert list(nets) == ['DRAM_D3']
    assert vipok == read_json('../r3/vipok.json')
    assert satgen.load_inputs()[0]['pads'][0]['x'] == 1.234567


GEO = {
    'vias': [{'x': 0.0, 'y': 0.0, 'd': 0.0, 'drill': 0.2, 'net': 'GND'}],
    'tracks': [{'l': 'I1', 'x1': 5.0, 'y1': -5.0, 'x2': 5.0, 'y2': 5.0, 'w': 0.1, 'net': 'GND'},
               {'l': 'I2', 'x1': 9.0, 'y1': -5.0, 'x2': 9.0, 'y2': 5.0, 'w': 0.1, 'net': 'GND'}],
    'pads': [{'ref': 'U1', 'x': 10.0, 'y': 0.0, 'w': 0.35, 'h': 0.35, 'lay': ['B'], 'drill': 0, 'net': 'A'},
             {'ref': 'R1', 'x': 20.0, 'y': 0.0, 'w': 1.0, 'h': 0.5, 'lay': ['F'], 'drill': 0, 'net': 'GND'},
             {'ref': 'J1', 'x': 30.0, 'y': 0.0, 'w': 1.5, 'h': 1.5, 'lay': ['F', 'B'], 'drill': 0.8, 'net': 'GND'}]}


def test_fixed_copper_reads_the_board_geometry(satgen):
    fc = satgen.FixedCopper(GEO, 0.09, 0.2, 0.35, 0.15)
    assert fc.circ[0] == ('*', 0.0, 0.0, 0.2, 0.1, 'GND')             # via without a pad size: 0.4 mm pad
    assert ('B', 10.0, 0.0, 0.175, 0.0, 'A') in fc.circ                 # BGA ball
    assert ('*', 30.0, 0.0, 0.75, 0.4, 'GND') in fc.circ                # plated hole
    assert [s[0] for s in fc.segs] == ['I1']                            # In2 is not routed
    assert ('F', 19.5, -0.25, 20.5, 0.25, 'GND') in fc.rects
    assert satgen.FixedCopper(GEO, 0.09, 0.2, 0.35, 0.15, fixv=(0.26, 0.1)).circ[0][3:5] == (0.13, 0.05)


def test_fixed_copper_clearance_of_segments_and_vias(satgen):
    ok = satgen.FixedCopper(GEO, 0.09, 0.2, 0.35, 0.15).ok
    assert ok('A', [('I1', 4.0, -1.0, 4.0, 1.0, 0.05)], [])
    assert not ok('A', [('I1', 4.9, -1.0, 4.9, 1.0, 0.05)], [])        # too close to the GND track
    assert ok('GND', [('I1', 4.9, -1.0, 4.9, 1.0, 0.05)], [])          # same net
    assert not ok('B', [('B', 10.2, -1.0, 10.2, 1.0, 0.05)], [])       # passes over another net's ball
    assert not ok('A', [('I1', 0.2, -1.0, 0.2, 1.0, 0.05)], [])        # too close to the via
    assert not ok('A', [('F', 19.0, -1.0, 21.0, 1.0, 0.05)], [])       # crosses the R1 pad
    assert ok('A', [('B', 19.0, -1.0, 21.0, 1.0, 0.05)], [])           # R1 is on F.Cu only
    assert not ok('A', [('F', 5.2, -1.0, 5.2, 1.0, 0.05)], [])         # F.Cu within RREF of an In1 track
    assert ok('A', [], [(2.0, 0.0)])
    assert not ok('A', [], [(0.4, 0.0)])                               # via next to a via
    assert not ok('A', [], [(5.2, 0.0)])                               # via on a track
    assert not ok('A', [], [(20.6, 0.0)])                              # via next to a pad
    assert ok('GND', [], [(20.6, 0.0)])


def seg_arrays(rows, vias=()):
    seg = np.array([r[1:] for r in rows], dtype=np.float64)
    sid = np.array([r[0] for r in rows], dtype=np.int64)
    via = np.array([v[1:] for v in vias] if vias else np.zeros((0, 2)), dtype=np.float64)
    vid = np.array([v[0] for v in vias], dtype=np.int64)
    return seg, sid, via, vid


def test_conflict_kernel(satgen):
    netid = np.array([0, 1, 0, 2], dtype=np.int64)        # options 0 and 2 belong to one net
    seg, sid, via, vid = seg_arrays([
        (0, 1, 0.0, 0.0, 0.0, 10.0, 0.05),     # option 0 on In1
        (1, 1, -1.0, 5.0, 1.0, 5.0, 0.05),     # option 1 crosses it on In1
        (2, 1, 0.1, 0.0, 0.1, 10.0, 0.05),     # option 2: same net as 0, no conflict with it
        (3, 3, 0.25, 0.0, 0.25, 10.0, 0.05),   # option 3 on F.Cu, 0.25 mm from option 0's In1 track (< RREF)
        (1, 2, 50.0, 0.0, 50.0, 1.0, 0.05),    # far away on In4
    ], [(1, 0.0, 20.0), (3, 0.3, 20.0), (2, 50.0, 0.5)])
    raw = satgen.conflicts(seg, sid, via, vid, netid, 0.09, 0.2, 0.35, 0.15, 0.30)
    json.dumps(raw)                            # python ints, as numba returns them
    # 0-1, 1-2 cross on In1; 0-3, 2-3 F.Cu within RREF of In1; 1-3 cross (and their vias are 0.3 mm apart);
    # option 2's via sits on option 1's In4 track
    assert {(min(a, b), max(a, b)) for a, b in raw} == {(0, 1), (0, 3), (1, 2), (1, 3), (2, 3)}
    # without the reference rule the F.Cu option still conflicts with option 1, which crosses it
    pairs0 = {(min(a, b), max(a, b)) for a, b in satgen.conflicts(seg, sid, via, vid, netid, 0.09, 0.2, 0.35, 0.15, 0.0)}
    assert pairs0 == {(0, 1), (1, 2), (1, 3)}
