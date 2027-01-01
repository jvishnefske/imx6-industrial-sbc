"""Board editing and dumping tools that need only a little of pcbnew, run on the recording stand-in (fakes/pcbnew.py):
tools/periph/dedupe_vias.py, tools/bus/fieldmod.py, tools/bus/dumpboard.py and tools/sat/extract.py."""
import pcbnew
import pytest

from toolharness import read_json, write_json

NM = 1_000_000          # pcbnew internal units per mm


def via(board, net, x_mm, y_mm, d_mm=0.35, drill_mm=0.15):
    v = pcbnew.PCB_VIA(board)
    v.SetNet(board.net(net))
    v.SetPosition(pcbnew.VECTOR2I(round(x_mm * NM), round(y_mm * NM)))
    v.SetWidth(round(d_mm * NM))
    v.SetDrill(round(drill_mm * NM))
    board.Add(v)
    return v


def track(board, net, layer, a, b, w_mm=0.1):
    t = pcbnew.PCB_TRACK(board)
    t.SetNet(board.net(net))
    t.SetLayer(layer)
    t.SetWidth(round(w_mm * NM))
    t.SetStart(pcbnew.VECTOR2I(round(a[0] * NM), round(a[1] * NM)))
    t.SetEnd(pcbnew.VECTOR2I(round(b[0] * NM), round(b[1] * NM)))
    board.Add(t)
    return t


def pad(number, net, x_mm, y_mm, w_mm=0.4, h_mm=0.4, layers=(pcbnew.F_Cu,), drill_mm=0.0):
    return pcbnew.PAD(number, net, round(x_mm * NM), round(y_mm * NM), round(w_mm * NM), round(h_mm * NM), layers,
                      drill=round(drill_mm * NM))


def board_file(tmp_path, name, board):
    """register board under tmp_path/name (with the .kicad_pro that save_board keeps) and return the path"""
    p = tmp_path / name
    p.write_text('(kicad_pcb)\n', encoding='utf-8')
    p.with_suffix('.kicad_pro').write_text('{"board": {}}\n', encoding='utf-8')
    pcbnew.register_board(p, board)
    return p


def test_dedupe_vias_keeps_the_first_via_per_net_and_position(tmp_path, run_tool, capsys):
    b = pcbnew.FakeBoard(nets=['GND', '+3V3'])
    first = via(b, 'GND', 10, 10)
    dup = via(b, 'GND', 10, 10)
    other_net = via(b, '+3V3', 10, 10)       # same place, other net: kept
    moved = via(b, 'GND', 10, 10.5)
    t = track(b, 'GND', pcbnew.F_Cu, (10, 10), (10, 10))
    pcb = board_file(tmp_path, 'b.kicad_pcb', b)
    run_tool('tools/periph/dedupe_vias.py', pcb)
    assert b.removed == [dup]
    assert b.GetTracks() == [first, other_net, moved, t]
    assert b.saved == [str(pcb)]
    assert (tmp_path / 'b.kicad_pro').read_text(encoding='utf-8') == '{"board": {}}\n', 'project file kept as it was'
    assert capsys.readouterr().out == 'duplicate vias removed 1\n'


def test_dedupe_vias_refuses_a_file_that_is_not_a_board(tmp_path, run_tool):
    p = tmp_path / 'b.txt'
    p.write_text('', encoding='utf-8')
    with pytest.raises(SystemExit, match='not a .kicad_pcb file'):
        run_tool('tools/periph/dedupe_vias.py', p)


def test_fieldmod_swaps_a_power_via_for_a_strap(tmp_path, run_tool, capsys):
    b = pcbnew.FakeBoard(nets=['/Power/GND', '/Power/NVCC_DRAM'])
    gone = via(b, '/Power/GND', 100.0, 110.0)
    kept = via(b, '/Power/GND', 100.8, 110.0)
    stub = track(b, '/Power/GND', pcbnew.B_Cu, (100.4, 110.0), (100.0, 110.0))          # removed, either end order
    other_layer = track(b, '/Power/GND', pcbnew.F_Cu, (100.0, 110.0), (100.4, 110.0))   # same points, other layer
    pcbnew.register_board(tmp_path / 'in.kicad_pcb', b)
    spec = write_json(tmp_path / 'spec.json', {
        'remove_vias': [[100.0, 110.0]],
        'remove_tracks': [['B', 100.0, 110.0, 100.4, 110.0]],
        'add_vias': [[101.6, 110.0, 'NVCC_DRAM', 0.4, 0.2]],
        'add_tracks': [['B', 'GND', 0.15, [[100.0, 110.0], [100.4, 110.4], [100.8, 110.0]]]]})
    run_tool('tools/bus/fieldmod.py', tmp_path / 'in.kicad_pcb', spec, tmp_path / 'out.kicad_pcb')
    assert b.removed == [gone, stub]
    assert kept in b.items
    assert other_layer in b.items
    new_via = b.vias()[-1]
    assert (new_via.GetNetname(), new_via.position, new_via.width, new_via.drill) == \
        ('/Power/NVCC_DRAM', pcbnew.VECTOR2I(101_600_000, 110 * NM), 400_000, 200_000)
    strap = b.tracks()[-2:]
    assert [(t.GetNetname(), t.layer, t.width, (t.start.x, t.start.y), (t.end.x, t.end.y)) for t in strap] == [
        ('/Power/GND', pcbnew.B_Cu, 150_000, (100 * NM, 110 * NM), (100_400_000, 110_400_000)),
        ('/Power/GND', pcbnew.B_Cu, 150_000, (100_400_000, 110_400_000), (100_800_000, 110 * NM))]
    assert b.saved == [str(tmp_path / 'out.kicad_pcb')]
    assert capsys.readouterr().out == 'removed 1 vias, 1 tracks; added 1 vias, 2 segments\n'


def test_fieldmod_refuses_an_ambiguous_short_net_name(tmp_path, run_tool):
    b = pcbnew.FakeBoard(nets=['/A/GND', '/B/GND'])
    pcbnew.register_board(tmp_path / 'in.kicad_pcb', b)
    spec = write_json(tmp_path / 'spec.json', {'add_vias': [[1, 1, 'GND', 0.4, 0.2]]})
    with pytest.raises(AssertionError):
        run_tool('tools/bus/fieldmod.py', tmp_path / 'in.kicad_pcb', spec, tmp_path / 'out.kicad_pcb')
    assert b.saved == []


def ddr_board():
    """U1 with one ball inside the DDR window (x 88..116, y 95..135 mm) and one outside, one via, one track."""
    u1 = pcbnew.FOOTPRINT('U1', [pad('A1', '/DDR/DRAM_D0', 100.0, 100.0, layers=(pcbnew.F_Cu,)),
                                 pad('W1', '/Power/GND', 50.0, 50.0)],
                          courtyard=pcbnew.BOX2I(99 * NM, 99 * NM, 101 * NM, 101 * NM))
    j1 = pcbnew.FOOTPRINT('J1', [pad('1', '/IO/TX', 110.0, 130.0, 1.0, 1.7, layers=(pcbnew.F_Cu, pcbnew.B_Cu),
                                     drill_mm=1.0)], flipped=True)
    r1 = pcbnew.FOOTPRINT('R1', [pad('1', '/IO/TX', 20.0, 20.0)],
                          courtyard=pcbnew.BOX2I(19 * NM, 19 * NM, 21 * NM, 21 * NM))     # courtyard outside
    c1 = pcbnew.FOOTPRINT('C1', [])                                                           # no courtyard
    b = pcbnew.FakeBoard(nets=['/DDR/DRAM_D0', '/Power/GND', '/IO/TX'], footprints=[u1, j1, r1, c1])
    via(b, '/DDR/DRAM_D0', 100.0, 100.5)
    track(b, '/DDR/DRAM_D0', pcbnew.In1_Cu, (100.0, 100.5), (100.0, 104.25), w_mm=0.09)
    return b


def test_dumpboard_writes_the_ddr_window_copper_and_courtyards(tmp_path, run_tool, capsys):
    pcbnew.register_board(tmp_path / 'b.kicad_pcb', ddr_board())
    run_tool('tools/bus/dumpboard.py', tmp_path / 'b.kicad_pcb', tmp_path / 'brd.json')
    out = read_json(tmp_path / 'brd.json')
    assert out['vias'] == [{'net': '/DDR/DRAM_D0', 'x': 100.0, 'y': 100.5, 'd': 0.35, 'drill': 0.15}]
    assert out['tracks'] == [{'net': '/DDR/DRAM_D0', 'l': 'In1.Cu', 'x1': 100.0, 'y1': 100.5, 'x2': 100.0,
                              'y2': 104.25, 'w': 0.09}]
    assert [(p['ref'], p['num'], p['lay'], p['drill']) for p in out['pads']] == [
        ('U1', 'A1', ['F'], 0.0), ('J1', '1', ['F', 'B'], 1.0)]
    assert out['pads'][1]['w'] == 1.0
    assert out['pads'][1]['h'] == 1.7
    assert out['crtyd_F'] == [[[99.0, 99.0], [101.0, 99.0], [101.0, 101.0], [99.0, 101.0]]]
    assert capsys.readouterr().out == '1 1 2\n'


def test_sat_extract_writes_every_pad_via_and_track_with_short_net_names(tmp_path, run_tool, capsys):
    pcbnew.register_board(tmp_path / 'b.kicad_pcb', ddr_board())
    run_tool('tools/sat/extract.py', tmp_path / 'b.kicad_pcb', tmp_path / 'geo.json')
    out = read_json(tmp_path / 'geo.json')
    assert [(p['ref'], p['num'], p['net'], p['lay']) for p in out['pads']] == [
        ('U1', 'A1', 'DRAM_D0', ['F']), ('U1', 'W1', 'GND', ['F']), ('J1', '1', 'TX', ['F', 'B']),
        ('R1', '1', 'TX', ['F'])]
    assert out['vias'] == [{'net': 'DRAM_D0', 'x': 100.0, 'y': 100.5, 'd': 0.35, 'drill': 0.15}]
    assert out['tracks'] == [{'net': 'DRAM_D0', 'l': 'I1', 'x1': 100.0, 'y1': 100.5, 'x2': 100.0, 'y2': 104.25,
                              'w': 0.09}]
    assert capsys.readouterr().out == '4 1 1\n'


def test_motor_board_post_removes_the_corridor_and_renames_the_guard_copper(tmp_path, run_tool, monkeypatch, capsys):
    monkeypatch.setenv('KICAD10_FOOTPRINT_DIR', str(tmp_path / 'footprints'))
    j11 = pcbnew.FOOTPRINT('J11', [pad('12', 'MOT_GG25', 1, 1), pad('13', 'MOT_OUT1', 1.5, 1)])
    b = pcbnew.FakeBoard(nets=['GND', 'MOT_GG25', 'MOT_OUT1'], footprints=[j11])
    corridor = pcbnew.ZONE('kopt-motor-corridor', rule_area=True)
    keepout = pcbnew.ZONE('keep-out-usb', rule_area=True)
    pour = pcbnew.ZONE('kopt-motor-corridor')                       # a copper pour of that name stays
    for z in (corridor, keepout, pour):
        b.Add(z)
    guard = track(b, 'MOT_GG25', pcbnew.In1_Cu, (1, 1), (1, 5))
    out1 = track(b, 'MOT_OUT1', pcbnew.In1_Cu, (1.5, 1), (1.5, 5))
    board_file(tmp_path, 'rex.kicad_pcb', b)
    run_tool('tools/periph/motor_board.py', 'post', tmp_path)
    assert b.removed == [corridor]
    assert b.Zones() == [keepout, pour]
    assert (guard.GetNetname(), out1.GetNetname()) == ('GND', 'MOT_OUT1')
    assert [p.GetNetname() for p in j11.Pads()] == ['GND', 'MOT_OUT1']
    assert b.saved == [str(tmp_path / 'rex.kicad_pcb')]
    assert capsys.readouterr().out == 'post: corridor removed, guard copper renamed to GND: 1\n'


@pytest.mark.parametrize('where', ['board', 'netlist'])
def test_motor_board_prep_refuses_paths_outside(tmp_path, run_tool, monkeypatch, where):
    monkeypatch.setenv('KICAD10_FOOTPRINT_DIR', str(tmp_path / 'footprints'))
    board_file(tmp_path, 'rex.kicad_pcb', pcbnew.FakeBoard())
    project, netlist = ('/etc', tmp_path / 'net.xml') if where == 'board' else (tmp_path, '/etc/hostname')
    with pytest.raises(SystemExit, match='pathguard: refusing'):
        run_tool('tools/periph/motor_board.py', 'prep', project, netlist, '1.5')


def test_tune_grows_the_short_net_of_a_byte_lane_with_45_degree_sawteeth(tmp_path, run_tool, capsys):
    """LANE0: DQS0_P/N are 21 mm, D0 20 mm. D0's vertical In1 run in the gap gets 4 sawteeth of 0.3 mm
    (4 x 0.6 x (sqrt2 - 1) = 0.994 mm); the strobe pair is already matched and stays as it is."""
    b = pcbnew.FakeBoard(nets=['/DDR/DRAM_D0', '/DDR/DRAM_DQS0_P', '/DDR/DRAM_DQS0_N'])
    d0 = track(b, '/DDR/DRAM_D0', pcbnew.In1_Cu, (100.0, 105.0), (100.0, 125.0), w_mm=0.1)
    p = track(b, '/DDR/DRAM_DQS0_P', pcbnew.In1_Cu, (102.0, 104.0), (102.0, 125.0), w_mm=0.1)
    n = track(b, '/DDR/DRAM_DQS0_N', pcbnew.In1_Cu, (104.0, 104.0), (104.0, 125.0), w_mm=0.1)
    pcbnew.register_board(tmp_path / 'in.kicad_pcb', b)
    lens = write_json(tmp_path / 'len.json', {'groups': {'LANE0': {'nets': {
        'D0': {'len': 20.0}, 'DQS0_P': {'len': 21.0}, 'DQS0_N': {'len': 21.0}}}}})
    run_tool('tools/bus/tune.py', tmp_path / 'in.kicad_pcb', lens, tmp_path / 'out.kicad_pcb',
             '--plan', tmp_path / 'plan.json')
    plan = read_json(tmp_path / 'plan.json')
    assert plan['targets'] == {'LANE0': 21.0}
    assert plan['nets'] == {'D0': {'need': 1.0, 'added': 0.994, 'short': 0.006}}
    assert b.removed == [d0]
    assert p in b.items
    assert n in b.items
    segs = [t for t in b.tracks() if t.GetNetname() == '/DDR/DRAM_D0']
    pts = [(t.start.x / NM, t.start.y / NM, t.end.x / NM, t.end.y / NM) for t in segs]
    assert pts[0][:2] == (100.0, 105.0)
    assert pts[-1][2:] == (100.0, 125.0)
    for (x1, y1, x2, y2), nxt in zip(pts, pts[1:] + [None]):
        assert y2 > y1, 'monotone in y'
        assert x1 == x2 or abs(abs(x2 - x1) - (y2 - y1)) < 1e-6, 'vertical or 45 deg only'
        assert max(x1, x2) <= 100.3 + 1e-9, 'amplitude 0.3 mm to one side'
        assert min(x1, x2) >= 100.0 - 1e-9, 'amplitude 0.3 mm to one side'
        if nxt:
            assert nxt[:2] == (x2, y2), 'connected'
        assert 109.8 - 1e-9 <= y1 or x1 == x2 == 100.0, 'sawteeth only inside the gap window'
    grown = sum(t.GetLength() for t in segs) / NM - 20.0
    assert grown == pytest.approx(0.994, abs=0.001)
    assert all(t.width == 100_000 and t.layer == pcbnew.In1_Cu for t in segs)
    assert b.saved == [str(tmp_path / 'out.kicad_pcb')]
    assert capsys.readouterr().out == "targets {'LANE0': 21.0}\nnets tuned 1 total added 0.99 mm\n"
