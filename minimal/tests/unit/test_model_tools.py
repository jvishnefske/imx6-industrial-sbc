"""Plain-python tools that rewrite solver and project JSON or the board text: tools/sat/exactxy.py,
tools/silk/silkpro.py, tools/topo/remap.py, tools/topo/remap_x.py and fab/attach3d.py."""
import re
import shutil

import pytest

from toolharness import MINIMAL, read_json, write_json


def test_exactxy_replaces_quantised_ends_with_the_option_coordinates(tmp_path, run_tool, capsys):
    sol = write_json(tmp_path / 'sol.json', {'sel': ['3', '7'], 'routed': ['DRAM_D0', 'DRAM_D1'],
                                             'XA': {'DRAM_D0': 101.58, 'DRAM_D1': 102.0},
                                             'XB': {'DRAM_D0': 99.0, 'DRAM_D1': 98.42}})
    opts = write_json(tmp_path / 'opts.json', {'opts': {
        '3': {'net': 'DRAM_D0', 'side': 'U1', 'xA': 101.583},
        '7': {'net': 'DRAM_D1', 'side': 'U2', 'xB': 98.417},
        '9': {'net': 'DRAM_D1', 'side': 'U1', 'xA': 1.0}}})          # not selected
    run_tool('tools/sat/exactxy.py', sol, opts)
    assert read_json(sol) == {'sel': ['3', '7'], 'routed': ['DRAM_D0', 'DRAM_D1'],
                              'XA': {'DRAM_D0': 101.583, 'DRAM_D1': 102.0},
                              'XB': {'DRAM_D0': 99.0, 'DRAM_D1': 98.417}}
    assert capsys.readouterr().out == 'exact XA/XB for 2 nets\n'


def test_silkpro_sets_the_silkscreen_rules_and_keeps_the_rest(tmp_path, run_tool):
    pro = write_json(tmp_path / 'rex.kicad_pro', {
        'board': {'design_settings': {
            'defaults': {'silk_line_width': 0.12, 'copper_line_width': 0.2},
            'rule_severities': {'silk_overlap': 'warning', 'unconnected_items': 'error'},
            'rules': {'min_silk_clearance': 0.0, 'min_track_width': 0.09}}},
        'meta': {'version': 3}})
    run_tool('tools/silk/silkpro.py', pro)
    d = read_json(pro)
    ds = d['board']['design_settings']
    assert ds['defaults'] == {'silk_line_width': 0.15, 'copper_line_width': 0.2, 'silk_text_size_h': 1.0,
                              'silk_text_size_v': 1.0, 'silk_text_thickness': 0.15, 'silk_text_upright': True}
    assert ds['rule_severities'] == {'silk_overlap': 'error', 'unconnected_items': 'error',
                                     'silk_over_copper': 'error', 'silk_edge_clearance': 'error'}
    assert ds['rules'] == {'min_silk_clearance': 0.1, 'min_track_width': 0.09, 'min_text_height': 0.8,
                           'min_text_thickness': 0.15}
    assert d['meta'] == {'version': 3}
    assert (tmp_path / 'rex.kicad_pro').read_text(encoding='utf-8').startswith('{\n  "board"'), 'indented JSON'


# Two models of the same strips: model B has other gap ids, fewer points and one extra line (y = 111.5) between A's
# lines. Point ids are their index in 'points', as build_model.py writes them.
MODEL_A = {
    'lines': [110.0, 112.0],
    'points': [{'id': 0, 'x': 100.0, 'y': 110.0, 'line': 0}, {'id': 1, 'x': 100.5, 'y': 112.0, 'line': 1},
               {'id': 2, 'x': 90.0, 'y': 112.0, 'line': 1}],
    'gaps': [{'id': 0, 'k': 0, 'l': 'I1', 'xa': 100.2, 'xb': 101.0},
             {'id': 1, 'k': 1, 'l': 'I1', 'xa': 100.0, 'xb': 100.4}]}
MODEL_B = {
    'lines': [110.0, 111.5, 112.0],
    'points': [{'id': 0, 'x': 100.0, 'y': 110.0, 'line': 0}, {'id': 1, 'x': 100.5, 'y': 112.0, 'line': 2}],
    'gaps': [{'id': 20, 'k': 0, 'l': 'I1', 'xa': 100.2, 'xb': 100.6, 'cap00': 1},
             {'id': 21, 'k': 0, 'l': 'I1', 'xa': 100.6, 'xb': 101.0, 'cap00': 1},
             {'id': 22, 'k': 2, 'l': 'I1', 'xa': 99.0, 'xb': 99.5, 'cap00': 1},
             {'id': 23, 'k': 2, 'l': 'I4', 'xa': 100.0, 'xb': 101.0, 'cap00': 2},
             {'id': 24, 'k': 2, 'l': 'I1', 'xa': 95.0, 'xb': 95.5, 'cap00': 1}],
    'params': {'track': {'field': [0.1], 'gap': [0.076]}, 'reach_pt': 0.19, 'reach_gap': 0.08,
               'B_LO': 109.0, 'B_HI': 125.0}}


def test_remap_carries_states_over_by_geometry(tmp_path, run_tool, capsys):
    sol_a = write_json(tmp_path / 'solA.json', {'sol': {
        'DRAM_D0': {'path': [{'k': 0, 'kind': 'start', 'id': 0}, {'k': 0, 'kind': 'gap', 'id': 0, 'pos': 100.7},
                             {'k': 1, 'kind': 'pass', 'id': 1, 'l': 'I1'}]},
        'DRAM_D1': {'path': [{'k': 1, 'kind': 'gap', 'id': 1, 'pos': 100.2}]},      # nearest I1 cell on line 2: 22
        'DRAM_D2': {'path': [{'k': 1, 'kind': 'end', 'id': 2}]}}})                  # point not in model B
    out = tmp_path / 'states.json'
    run_tool('tools/topo/remap.py', write_json(tmp_path / 'A.json', MODEL_A), sol_a,
             write_json(tmp_path / 'B.json', MODEL_B), out)
    assert read_json(out) == {'DRAM_D0': [['P', 0], ['G', 21], ['T', 1, 'I1']], 'DRAM_D1': [['G', 22]]}
    assert capsys.readouterr().out == "mapped 2 dropped {'DRAM_D2': 'point (90.000,112.000)'}\n"


def test_remap_drops_nets_on_lines_the_new_model_lacks(monkeypatch):
    import importlib
    monkeypatch.syspath_prepend(str(MINIMAL / 'tools' / 'topo'))
    remap = importlib.import_module('remap')
    model_b = dict(MODEL_B, lines=[110.0, 111.9])          # A's line 112.0 has no match within 1 um
    sol = {'sol': {'DRAM_D0': {'path': [{'k': 0, 'kind': 'start', 'id': 0}, {'k': 1, 'kind': 'end', 'id': 1}]}}}
    assert remap.remap(MODEL_A, sol, model_b) == ({}, {'DRAM_D0': 'line 1'})


def test_remap_x_seeds_cells_from_realised_positions_and_checks_reach_and_capacity(tmp_path, run_tool, capsys):
    dumpx = write_json(tmp_path / 'dumpx.json', {
        'DRAM_D0': [{'k': 0, 'kind': 'start', 'id': 0}, {'k': 1, 'kind': 'pass', 'id': 1, 'l': 'I1'}],
        'DRAM_D1': [{'k': 0, 'kind': 'gap', 'l': 'I1', 'x': 100.3}, {'k': 1, 'kind': 'gap', 'l': 'I4', 'x': 100.5}],
        'DRAM_D2': [{'k': 0, 'kind': 'gap', 'l': 'I1', 'x': 100.4}],                 # same cell as D1: over capacity
        'DRAM_D3': [{'k': 0, 'kind': 'gap', 'l': 'I1', 'x': 105.0}],                 # no cell there
        'DRAM_D4': [{'k': 0, 'kind': 'gap', 'l': 'I1', 'x': 100.9}, {'k': 1, 'kind': 'gap', 'l': 'I1', 'x': 95.2}],
        'DRAM_D5': [{'k': 1, 'kind': 'end', 'id': 2}]})                               # point not in model B
    out = tmp_path / 'states.json'
    run_tool('tools/topo/remap_x.py', write_json(tmp_path / 'A.json', MODEL_A), dumpx,
             write_json(tmp_path / 'B.json', MODEL_B), out)
    # D4 jumps from x 100.9 to 95.2 over 2 mm of y: further than reach allows
    assert read_json(out) == {'DRAM_D0': [['P', 0], ['T', 1, 'I1']]}
    assert capsys.readouterr().out == ("seeded 1 left out 5 {'DRAM_D1': 'cap', 'DRAM_D2': 'cap', "
                                       "'DRAM_D3': 'no cell', 'DRAM_D4': 'reach', 'DRAM_D5': 'point'}\n")


def model_offsets(text):
    """{(reference, model file): (x, y, z, rz)} of the footprints' 3D models"""
    out = {}
    for fp in re.finditer(r'\(footprint "[^"]+".*?\n\t\)\n', text, re.S):
        body = fp.group(0)
        ref = re.search(r'\(property "Reference" "([^"]+)"', body).group(1)
        for m in re.finditer(r'\(model "([^"]+)"\s*\(offset\s*\(xyz ([-\d.]+) ([-\d.]+) ([-\d.]+)\)\s*\)'
                             r'.*?\(rotate\s*\(xyz [-\d.]+ [-\d.]+ ([-\d.]+)\)', body, re.S):
            out[(ref, m.group(1))] = tuple(round(float(v), 4) for v in m.groups()[1:])
    return out


@pytest.fixture(scope='module')
def committed_board():
    return (MINIMAL / 'rex.kicad_pcb').read_text(encoding='utf-8')


def test_attach3d_is_idempotent_on_the_committed_board(tmp_path, run_tool, committed_board, capsys):
    shutil.copy(MINIMAL / 'rex.kicad_pcb', tmp_path / 'rex.kicad_pcb')
    run_tool('fab/attach3d.py', tmp_path, MINIMAL / 'fab' / 'easyeda_ref')
    after = (tmp_path / 'rex.kicad_pcb').read_text(encoding='utf-8')
    assert model_offsets(after) == model_offsets(committed_board)
    log = capsys.readouterr().out.splitlines()
    usb = [line for line in log if line.startswith('J4 ') or line.startswith('J5 ')]
    assert len(usb) == 2
    assert all(' rot   0 ' in line and line.endswith(' rz 180') for line in usb)
    assert any(line.startswith('TP') and line.endswith('stock -> (no model)') for line in log)


def test_attach3d_turns_the_easyeda_model_with_the_footprint_pads(tmp_path, run_tool, committed_board, capsys):
    """J5 (USB-C) alone, its pads turned 90 deg: the best pad fit is at 90 deg and the model turns with it"""
    fp = next(m.group(0) for m in re.finditer(r'\(footprint "Connector_USB:USB_C_Receptacle_HRO_TYPE-C-31-M-12".*?\n\t\)\n',
                                               committed_board, re.S)
              if '(property "Reference" "J5"' in m.group(0))

    def turn(m):
        x, y = float(m.group(1)), float(m.group(2))
        return m.group(0).replace(f'(at {m.group(1)} {m.group(2)}', f'(at {-y:g} {x:g}', 1)
    turned = re.sub(r'\(pad "?[^"\s]*"? \w+ \w+\s*\(at ([-\d.]+) ([-\d.]+)', turn, fp)
    (tmp_path / 'rex.kicad_pcb').write_text('(kicad_pcb\n\t' + turned + ')\n', encoding='utf-8')
    run_tool('fab/attach3d.py', tmp_path, MINIMAL / 'fab' / 'easyeda_ref')
    (line,) = capsys.readouterr().out.splitlines()
    assert line.startswith('J5 ')
    assert ' rot  90 ' in line
    assert line.endswith(' rz 90')
    ((key, (_, _, z, rz)),) = model_offsets((tmp_path / 'rex.kicad_pcb').read_text(encoding='utf-8')).items()
    assert key == ('J5', '${KIPRJMOD}/rex.3dshapes/USB-C_SMD-TYPE-C-31-M-12_1.step')
    assert (z, rz) == (0.85, 90.0)


def vertical(layer, x, y0=111.2, y1=121.2):
    return [layer, [x, y0], [x, y1]]


def test_bus_metrics_count_bends_and_runs_at_bus_pitch(tmp_path, run_tool, capsys):
    import json
    sol = write_json(tmp_path / 'sol.json', {'nets': {
        'DRAM_D0': {'segs': [vertical('I1', 100.0)]},
        'DRAM_D1': {'segs': [vertical('I1', 100.2)]},                  # 0.2 mm next to D0 the whole way
        'DRAM_A1': {'segs': [['I4', [105.0, 111.2], [105.0, 115.0]], ['I4', [105.0, 115.0], [106.0, 116.0]],
                             ['I4', [106.0, 116.0], [106.0, 121.2]]]},   # a 45 deg jog: two bends, alone on I4
        'DRAM_DQS1_P': {'segs': [vertical('B', 90.0, 111.2, 116.2)]},    # half the gap, coupled pair pitch 0.25
        'DRAM_DQS1_N': {'segs': [vertical('B', 90.25, 111.2, 116.2)]}}})
    report = tmp_path / 'metrics.json'
    run_tool('tools/bus/metrics.py', sol, '--json', report)
    out = read_json(report)
    assert out['bends'] == {'DRAM_D0': 0, 'DRAM_D1': 0, 'DRAM_A1': 2, 'DRAM_DQS1_P': 0, 'DRAM_DQS1_N': 0}
    assert out['parallel'] == {'DRAM_D0': 1.0, 'DRAM_D1': 1.0, 'DRAM_A1': 0.0, 'DRAM_DQS1_P': 1.0, 'DRAM_DQS1_N': 1.0}
    assert out['groups'] == {
        'lane0': {'nets': 2, 'bends_per_net': 0.0, 'parallel_frac': 1.0},
        'lane1': {'nets': 2, 'bends_per_net': 0.0, 'parallel_frac': 1.0},
        'addr_cmd': {'nets': 1, 'bends_per_net': 2.0, 'parallel_frac': 0.0},
        'all': {'nets': 5, 'bends_per_net': 0.4, 'parallel_frac': 0.8}}
    assert json.loads(capsys.readouterr().out) == out['groups']


def test_gapgeo_realises_straight_runs_and_doglegs_with_clearance(tmp_path, run_tool, monkeypatch, capsys):
    """x 90..92 mm keeps clear of the fixed gap vias; YA..YB is the gap"""
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / 'nets.json', {n: {'U1': ['A1', 90.0], 'U2': ['B1', 91.0]}
                                        for n in ('DRAM_D0', 'DRAM_D1', 'DRAM_D2', 'DRAM_D3')})
    sol = write_json(tmp_path / 'sol.json', {
        'sel': ['0'], 'routed': ['DRAM_D0', 'DRAM_D1', 'DRAM_D2', 'DRAM_D3'],
        'layer': {'DRAM_D0': 'I1', 'DRAM_D1': 'I1', 'DRAM_D2': 'I4', 'DRAM_D3': 'I1'},
        'XA': {'DRAM_D0': 90.0, 'DRAM_D1': 90.2, 'DRAM_D2': 91.0, 'DRAM_D3': 90.0},
        'XB': {'DRAM_D0': 90.0, 'DRAM_D1': 91.0, 'DRAM_D2': 90.5, 'DRAM_D3': 90.0}})
    opts = write_json(tmp_path / 'opts.json', {'YA': 110.0, 'YB': 112.0,
                                               'opts': {'0': {'net': 'DRAM_D0', 'vias': []}}})
    out = tmp_path / 'gap.json'
    with pytest.raises(SystemExit) as done:          # the script ends with sys.exit() after writing the result
        run_tool('tools/sat/gapgeo.py', sol, opts, out)
    assert done.value.code is None
    res = read_json(out)
    # D3 runs where D0 already is, on the same layer: it cannot be placed
    assert res['fails'] == ['DRAM_D3']
    assert res['gap'] == {
        'DRAM_D0': [[90.0, 110.0, 90.0, 112.0]],
        'DRAM_D1': [[90.2, 110.0, 91.0, 110.8], [91.0, 110.8, 91.0, 112.0]],       # 45 deg jog right away
        'DRAM_D2': [[91.0, 110.0, 90.5, 110.5], [90.5, 110.5, 90.5, 112.0]]}       # other layer: no conflict
    assert capsys.readouterr().out == "gap realized 3 fails ['DRAM_D3']\n"


def point(pid, x, y, line, layers=('B', 'I1', 'I4'), kind='ball'):
    return {'id': pid, 'x': x, 'y': y, 'line': line, 'layers': list(layers), 'kind': kind}


def test_encode_route_turns_board_copper_into_model_states(tmp_path, run_tool, capsys):
    nets = ['DRAM_D0', 'DRAM_D1', 'DRAM_D2', 'DRAM_D3']
    model = write_json(tmp_path / 'model.json', {
        'lines': [110.0, 110.5, 111.0], 'nets': nets,
        'points': [point(0, 100.0, 110.0, 0), point(1, 100.0, 111.0, 2), point(2, 105.0, 110.0, 0),
                   point(3, 105.0, 111.0, 2), point(4, 102.0, 110.5, 1, ('I1', 'I4'), 'site'),
                   point(5, 102.0, 110.0, 0), point(6, 102.0, 111.0, 2), point(7, 90.0, 110.0, 0),
                   point(8, 90.0, 111.0, 2)],
        'gaps': [{'id': 0, 'k': 1, 'l': 'I1', 'xa': 99.8, 'xb': 100.2}],
        'start': {'DRAM_D0': 0, 'DRAM_D1': 2, 'DRAM_D2': 5, 'DRAM_D3': 7},
        'end': {'DRAM_D0': {'B1': 1}, 'DRAM_D1': {'B2': 3}, 'DRAM_D2': {'B3': 6}, 'DRAM_D3': {'B4': 8}},
        'cand_end': {n: {'noswap': [b]} for n, b in zip(nets, ('B1', 'B2', 'B3', 'B4'))}})

    def trk(net, layer, x1, y1, x2, y2):
        return {'net': net, 'l': layer, 'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2}
    geo = write_json(tmp_path / 'geo.json', {
        'pads': [{'ref': 'U2', 'num': b, 'net': n} for n, b in zip(nets[:3], ('B1', 'B2', 'B3'))],  # D3 unrouted
        'tracks': [trk('DRAM_D0', 'I1', 100.0, 110.0, 100.0, 111.0),
                   trk('DRAM_D1', 'I1', 105.0, 110.0, 105.0, 111.0),                  # runs where no gap is
                   trk('DRAM_D2', 'I1', 102.0, 110.0, 102.0, 110.5), trk('DRAM_D2', 'I4', 102.0, 110.5, 102.0, 111.0),
                   trk('DRAM_D2', 'F', 0.0, 0.0, 0.0, 1.0)],                           # F.Cu is not modelled
        'vias': [{'net': 'DRAM_D2', 'x': 102.0, 'y': 110.5}]})
    out = tmp_path / 'fixed.json'
    run_tool('tools/topo/encode_route.py', geo, model, out)
    assert read_json(out) == {'DRAM_D0': [['P', 0], ['G', 0], ['P', 1]], 'DRAM_D2': [['P', 5], ['P', 4], ['P', 6]]}
    assert capsys.readouterr().out.splitlines() == [
        'encoded 2 nets; problems in 1', '  DRAM_D1 k1 y110.50 I1 x=105.000 in no gap ']

    run_tool('tools/topo/encode_route.py', geo, model, out, 'DRAM_D0')
    assert read_json(out) == {'DRAM_D0': [['P', 0], ['G', 0], ['P', 1]]}


def test_plot_bench_fits_solve_time_against_model_size(tmp_path, run_tool):
    """solve time 10^(-2 + 0.0005 C): the semi-log fit recovers it exactly; a capped run stays out of the fit"""
    rows = [{'nets': n, 'cp_constraints': c, 'solve_s': 10 ** (-2 + 0.0005 * c), 'status': 'OPTIMAL'}
            for n, c in ((8, 1000), (16, 2000), (32, 4000), (48, 6000))]
    rows += [{'nets': 64, 'cp_constraints': 9000, 'solve_s': 600.0, 'status': 'FEASIBLE'},
             {'nets': 2, 'cp_constraints': 0, 'solve_s': 0.1, 'status': 'OPTIMAL'}]       # no size: not plotted
    bench = write_json(tmp_path / 'bench.json', rows)
    run_tool('tools/topo/plot_bench.py', bench, tmp_path / 'bench.png')
    fit = read_json(tmp_path / 'bench_fit.json')
    assert fit['n'] == 4
    assert fit['exp_log10_slope'] == pytest.approx(0.0005)
    assert fit['exp_log10_intercept'] == pytest.approx(-2.0)
    assert fit['r_semilog'] == pytest.approx(1.0)
    assert fit['doubling_constraints'] == pytest.approx(602.06, abs=0.01)
    png = (tmp_path / 'bench.png').read_bytes()
    assert png.startswith(b'\x89PNG\r\n\x1a\n')


SAT_DATA = MINIMAL / 'tools' / 'sat' / 'data'      # snapshot of the board's DDR region (extract.py) and the nets


def test_build_model_cuts_the_ddr_region_into_lines_gaps_and_points(tmp_path, run_tool, capsys):
    out = tmp_path / 'model.json'
    run_tool('tools/topo/build_model.py', SAT_DATA / 'geo.json', SAT_DATA / 'nets.json', out, '-')
    m = read_json(out)
    nets = read_json(SAT_DATA / 'nets.json')
    assert sorted(m['nets']) == sorted(nets)
    assert m['lines'] == sorted(m['lines'])
    assert len(set(m['lines'])) == len(m['lines'])
    assert [p['id'] for p in m['points']] == list(range(len(m['points'])))
    assert set(m['start']) == set(m['end']) == set(nets)
    for n, e in nets.items():           # each net starts on its U1 ball and may end on its U2 ball
        start = m['points'][m['start'][n]]
        assert (start['x'], start['y']) == pytest.approx((e['U1'][1], e['U1'][2]))
        assert e['U2'][0] in m['end'][n]
    for g in m['gaps']:
        assert 93.5 <= g['xa'] < g['xb'] <= 112.5
        assert g['l'] in ('B', 'I1', 'I4')
        assert 0 <= g['k'] < len(m['lines'])
    assert capsys.readouterr().out.splitlines()[-1].startswith('lines %d gaps %d points %d'
                                                                % (len(m['lines']), len(m['gaps']), len(m['points'])))


def test_lattice_blocks_only_the_pieces_near_fixed_copper(tmp_path, run_tool, capsys):
    """one 0.4 mm GND via at (100, 115) in an otherwise empty region: it blocks via nodes and segments around it"""
    brd = write_json(tmp_path / 'brd.json', {'pads': [], 'tracks': [],
                                             'vias': [{'net': 'GND', 'x': 100.0, 'y': 115.0, 'd': 0.4, 'drill': 0.2}]})
    all_nets = read_json(SAT_DATA / 'nets.json')
    nets = write_json(tmp_path / 'nets.json', {n: all_nets[n] for n in ('DRAM_A0', 'DRAM_A1')})
    run_tool('tools/bus/lattice.py', brd, nets, tmp_path / 'lat.json')
    lat = read_json(tmp_path / 'lat.json')
    assert (lat['X0'], lat['Y0'], lat['STEP'], lat['NX'], lat['NR']) == (94.0, 104.8, 0.1, 171, 239)
    a0 = all_nets['DRAM_A0']
    assert lat['term']['DRAM_A0'] == {'i1': round((a0['U1'][1] - 94.0) / 0.1), 'r1': round((a0['U1'][2] - 104.8) / 0.1),
                                      'i2': round((a0['U2'][1] - 94.0) / 0.1), 'r2': round((a0['U2'][2] - 104.8) / 0.1),
                                      'b1': a0['U1'][0], 'b2': a0['U2'][0]}
    assert lat['via']
    assert all(v == ['GND'] for v in lat['via'].values())
    for key in lat['via']:                  # 'r,i': a new 0.35 mm via there would break clearance to the GND via
        r, i = map(int, key.split(','))
        assert ((94.0 + 0.1 * i - 100.0) ** 2 + (104.8 + 0.1 * r - 115.0) ** 2) ** 0.5 < 0.7
    assert '102,60' in lat['via']                                  # right on the fixed via
    assert all(v == ['GND'] for v in lat['seg'].values())
    assert lat['fixed_vip'] == {}
    assert 'via nodes 40869 blocked %d' % len(lat['via']) in capsys.readouterr().err
