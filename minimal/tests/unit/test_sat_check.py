"""tools/sat/check.py, check5.py, check7.py and check8.py (shared input step in satcheck.py): the routing rules they
check on the DDR nets of a routed board, on the recording pcbnew stand-in."""
import pcbnew
import pytest

from toolharness import MINIMAL, write_json

NM = 1_000_000
NETS = {
    'DRAM_D3': {'U1': ['AA5', 106.4, 106.4, True], 'U2': ['C8', 107.4, 123.0, False]},
    'DRAM_D10': {'U1': ['AB5', 100.0, 106.4, True], 'U2': ['C9', 100.0, 123.0, False]},
    'DRAM_A2': {'U1': ['AC5', 110.0, 106.4, True], 'U2': ['C10', 110.0, 123.0, False]},
}


@pytest.fixture
def satcheck(monkeypatch):
    monkeypatch.syspath_prepend(str(MINIMAL / 'tools' / 'sat'))
    import satcheck as module
    return module


def track(board, net, layer, x1, y1, x2, y2, w=0.09):
    t = pcbnew.PCB_TRACK(board)
    t.SetNet(board.net('/DDR/' + net))
    t.SetLayer(layer)
    t.SetStart(pcbnew.VECTOR2I(pcbnew.FromMM(x1), pcbnew.FromMM(y1)))
    t.SetEnd(pcbnew.VECTOR2I(pcbnew.FromMM(x2), pcbnew.FromMM(y2)))
    t.SetWidth(pcbnew.FromMM(w))
    board.Add(t)
    return t


def via(board, net, x, y):
    v = pcbnew.PCB_VIA(board)
    v.SetNet(board.net('/DDR/' + net))
    v.SetPosition(pcbnew.VECTOR2I(pcbnew.FromMM(x), pcbnew.FromMM(y)))
    v.SetWidth(350_000)
    v.SetDrill(150_000)
    board.Add(v)
    return v


def route_good(board, net='DRAM_D3'):
    """U1 ball -> 0.6 mm B.Cu escape -> via -> In1 down, one 45 deg jog -> via -> 0.6 mm B.Cu -> U2 ball"""
    track(board, net, pcbnew.B_Cu, 106.4, 106.4, 106.4, 107.0)
    via(board, net, 106.4, 107.0)
    track(board, net, pcbnew.In1_Cu, 106.4, 107.0, 106.4, 121.4)
    track(board, net, pcbnew.In1_Cu, 106.4, 121.4, 107.4, 122.4)
    via(board, net, 107.4, 122.4)
    track(board, net, pcbnew.B_Cu, 107.4, 122.4, 107.4, 123.0)


def route_bad(board, net='DRAM_D10'):
    """three vias, F.Cu and In4 used, never reaches the U2 ball"""
    track(board, net, pcbnew.B_Cu, 100.0, 106.4, 100.0, 107.0)
    for y in (107.0, 110.0, 115.0):
        via(board, net, 100.0, y)
    track(board, net, pcbnew.F_Cu, 100.0, 107.0, 100.0, 110.0)
    track(board, net, pcbnew.In4_Cu, 100.0, 110.0, 100.0, 115.0)
    track(board, net, pcbnew.In1_Cu, 100.0, 115.0, 100.0, 118.0)


def boards(tmp_path):
    names = ['/DDR/' + n for n in NETS] + ['GND']
    bga = [pcbnew.FOOTPRINT(ref, pads=[pcbnew.PAD(NETS[n][ref][0], '/DDR/' + n, pcbnew.FromMM(NETS[n][ref][1]),
                                                  pcbnew.FromMM(NETS[n][ref][2]), 350_000, 350_000, [pcbnew.B_Cu])
                                       for n in NETS])
           for ref in ('U1', 'U2')]
    base = pcbnew.register_board(tmp_path / 'base.kicad_pcb', pcbnew.FakeBoard(nets=names, footprints=bga))
    board = pcbnew.register_board(tmp_path / 'r.kicad_pcb', pcbnew.FakeBoard(nets=names, footprints=bga))
    for b in (base, board):                           # fixed copper of the pre-SAT board: an A2 stub
        track(b, 'DRAM_A2', pcbnew.In1_Cu, 110.0, 106.4, 110.0, 108.0)
    route_good(board)
    route_bad(board)
    return str(tmp_path / 'r.kicad_pcb'), str(tmp_path / 'base.kicad_pcb')


@pytest.fixture
def routed(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / 'nets.json', NETS)
    return boards(tmp_path)


def test_load_routes_keeps_only_the_added_ddr_copper(routed, satcheck):
    board, nets, tr, vi = satcheck.load_routes(['check.py', *routed])
    assert board is pcbnew.LoadBoard(routed[0])
    assert nets == NETS
    assert sorted(tr) == ['DRAM_D10', 'DRAM_D3']              # the A2 stub is also on the baseline board
    assert tr['DRAM_D3'][0] == ('B', 106.4, 106.4, 106.4, 107.0)
    assert vi['DRAM_D3'] == [(106.4, 107.0), (107.4, 122.4)]
    assert [s[0] for s in tr['DRAM_D10']] == ['B', 'F', 'I4', 'I1']
    _, _, tr1, _ = satcheck.load_routes(['check.py', routed[0]])     # no baseline: the stub counts too
    assert tr1['DRAM_A2'] == [('I1', 110.0, 106.4, 110.0, 108.0)]


def test_load_routes_names_an_unknown_layer(routed, satcheck):
    track(pcbnew.LoadBoard(routed[0]), 'DRAM_A2', pcbnew.In2_Cu, 110.0, 110.0, 110.0, 111.0)
    _, _, tr, _ = satcheck.load_routes(['check.py', *routed])
    assert tr['DRAM_A2'] == [('?', 110.0, 110.0, 110.0, 111.0)]


def report(out):
    """checker output -> {short net: error text}, plus its summary line"""
    rows = {}
    for line in out.splitlines():
        if line.startswith(('D3 ', 'D10 ', 'A2 ')):
            rows[line.split()[0]] = line
    return rows, [line for line in out.splitlines() if line.startswith('routed nets')]


@pytest.mark.parametrize('script', ['check.py', 'check5.py', 'check7.py', 'check8.py'])
def test_checkers_pass_the_good_route_and_flag_the_bad_one(routed, run_tool, capsys, script):
    try:
        run_tool('tools/sat/' + script, *routed)
    except (AssertionError, SystemExit):
        pass                                      # a checker may end with an assert / exit code on violations
    rows, summary = report(capsys.readouterr().out)
    assert set(rows) == {'D3', 'D10'}
    assert rows['D3'].endswith('[]'), rows['D3']
    assert 'vias' in rows['D10'], rows['D10']
    assert 'not connected' in rows['D10'], rows['D10']
    assert summary == ['routed nets 2 violating 1']


def test_chancount_counts_the_nets_through_each_ball_channel(tmp_path, run_tool, capsys):
    mm = pcbnew.FromMM
    u1 = pcbnew.FOOTPRINT('U1', pads=[pcbnew.PAD(str(i), 'GND', mm(x), mm(y), 350_000, 350_000, [pcbnew.B_Cu])
                                      for i, (x, y) in enumerate([(0, 0), (0.8, 0), (0, 0.8)])])
    board = pcbnew.register_board(tmp_path / 'r.kicad_pcb', pcbnew.FakeBoard(
        nets=['/DDR/DRAM_D0', '/DDR/DRAM_D1'], footprints=[u1, pcbnew.FOOTPRINT('U2')]))
    track(board, 'DRAM_D0', pcbnew.B_Cu, 0.35, -1.0, 0.35, 0.5)      # both cross the channel (0,0)-(0.8,0)
    track(board, 'DRAM_D1', pcbnew.B_Cu, 0.45, -1.0, 0.45, 0.5)
    via(board, 'DRAM_D0', 0.35, 0.5)
    run_tool('tools/sat/chancount.py', tmp_path / 'r.kicad_pcb')
    out = capsys.readouterr().out.splitlines()
    assert "('U1', 'B.Cu pads', 0) 1" in out                         # (0,0)-(0,0.8): free
    assert "('U1', 'B.Cu pads', 2) 1" in out
    assert out[-1] == "examples {('U1', 'B.Cu pads'): ((0.0, 0.0), (0.8, 0.0), ['/DDR/DRAM_D0', '/DDR/DRAM_D1'])}"


def test_lenrep_reports_lengths_against_the_lane_reference(tmp_path, run_tool, capsys, monkeypatch):
    nets = __import__('json').loads((MINIMAL / 'tools' / 'sat' / 'data' / 'nets.json').read_text())
    monkeypatch.chdir(tmp_path)
    write_json(tmp_path / 'nets.json', nets)
    board = pcbnew.register_board(tmp_path / 'r.kicad_pcb', pcbnew.FakeBoard(nets=['/DDR/' + n for n in nets]))
    for n in ('DRAM_DQS0_P', 'DRAM_D3'):                              # straight B.Cu from ball to ball
        (_, x1, y1, _), (_, x2, y2, _) = nets[n]['U1'], nets[n]['U2']
        track(board, n, pcbnew.B_Cu, x1, y1, x2, y2)
    run_tool('tools/sat/lenrep.py', tmp_path / 'r.kicad_pcb')
    out = capsys.readouterr().out.splitlines()
    ref = pcbnew.LoadBoard(str(tmp_path / 'r.kicad_pcb')).tracks()[0].GetLength() / NM
    d3 = pcbnew.LoadBoard(str(tmp_path / 'r.kicad_pcb')).tracks()[1].GetLength() / NM
    assert out[0] == f'== LANE0 (ref DQS0_P, ±0.635): ref DQS0_P = {ref:.2f} mm'
    within = abs(d3 - ref) <= 0.635
    assert out[1] == f'   routed 2/11; within tol {int(within)}; out of tol {[] if within else [("D3", round(d3 - ref, 2))]}'
    assert out[2] == f'   lengths: D3 {d3:.1f}'
    assert out[3].startswith('   unrouted: D0, D1, D2, D4')
    assert out[4].endswith('ref DQS1_P = UNROUTED')
    assert out[-1] == 'RESET_B UNROUTED'
