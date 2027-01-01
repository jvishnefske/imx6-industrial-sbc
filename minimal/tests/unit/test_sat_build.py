"""tools/sat/build.py, build5.py and build7.py (shared code in satbuild.py): the copper they add to a board for a
solved DDR routing (selected option segments and vias + gap legs), checked on the recording pcbnew stand-in."""
import pcbnew
import pytest

from toolharness import write_json

NM = 1_000_000          # pcbnew internal units per mm


def inputs(tmp_path, gap_legs, swapvias=()):
    board = pcbnew.register_board(tmp_path / 'in.kicad_pcb',
                                  pcbnew.FakeBoard(nets=['/DDR/DRAM_D0', '/DDR/DRAM_D1', '/DDR/DRAM_A3', 'GND']))
    sol = write_json(tmp_path / 'sol.json', {
        'routed': ['DRAM_D0', 'DRAM_D1', 'DRAM_A3'],     # A3 is routed but has no gap legs -> skipped
        'sel': ['0', '2', '3'],
        'layer': {'DRAM_D0': 'I1', 'DRAM_D1': 'I4'}})
    opts = write_json(tmp_path / 'opts.json', {'opts': {
        '0': {'net': 'DRAM_D0', 'segs': [['B', 10.0, 20.0, 10.0, 21.0, 0.05], ['I1', 10.0, 21.0, 10.0, 21.0, 0.05]],
              'vias': [[10.0, 21.0]]},
        '1': {'net': 'DRAM_D1', 'segs': [['B', 1, 1, 2, 2, 0.05]], 'vias': []},          # not selected
        '2': {'net': 'DRAM_D1', 'segs': [['I4', 12.0, 20.0, 12.5, 20.5, 0.038]], 'vias': []},
        '3': {'net': 'DRAM_A3', 'segs': [['B', 0, 0, 1, 1, 0.05]], 'vias': [[0, 0]]}}})
    gap = write_json(tmp_path / 'gap.json', {'gap': gap_legs, 'swapvias': list(swapvias)})
    return board, [str(tmp_path / 'in.kicad_pcb'), sol, opts, gap, str(tmp_path / 'out.kicad_pcb')]


def summary(board):
    tracks = [(pcbnew.LAYER_NAMES[t.layer], t.GetNetname(), t.width, (t.start.x, t.start.y), (t.end.x, t.end.y))
              for t in board.tracks()]
    vias = [(v.GetNetname(), (v.position.x, v.position.y), v.width, v.drill, v.layers) for v in board.vias()]
    return tracks, vias


def test_v4_build_adds_selected_options_and_gap_legs_on_the_solution_layer(tmp_path, run_tool, capsys):
    board, argv = inputs(tmp_path, {'DRAM_D0': [[10.0, 21.0, 10.5, 25.0]], 'DRAM_D1': [[12.5, 20.5, 12.5, 25.0]]})
    run_tool('tools/sat/build.py', *argv)
    tracks, vias = summary(board)
    w = 90_000                                   # v4 segments carry no width: 0.09 mm
    assert tracks == [
        ('B.Cu', '/DDR/DRAM_D0', w, (10 * NM, 20 * NM), (10 * NM, 21 * NM)),    # zero-length I1 segment dropped
        ('In4.Cu', '/DDR/DRAM_D1', w, (12 * NM, 20 * NM), (12_500_000, 20_500_000)),
        ('In1.Cu', '/DDR/DRAM_D0', w, (10 * NM, 21 * NM), (10_500_000, 25 * NM)),
        ('In4.Cu', '/DDR/DRAM_D1', w, (12_500_000, 20_500_000), (12_500_000, 25 * NM))]
    assert vias == [('/DDR/DRAM_D0', (10 * NM, 21 * NM), 350_000, 150_000, (pcbnew.F_Cu, pcbnew.B_Cu))]
    assert board.saved == [str(tmp_path / 'out.kicad_pcb')]
    assert capsys.readouterr().out.split() == ['nets', '2', 'tracks', '4', 'vias', '1']


def test_v5_build_uses_the_option_half_width(tmp_path, run_tool):
    board, argv = inputs(tmp_path, {'DRAM_D0': [], 'DRAM_D1': []})
    run_tool('tools/sat/build5.py', *argv)
    tracks, _ = summary(board)
    assert [(t[1], t[2]) for t in tracks] == [('/DDR/DRAM_D0', 100_000), ('/DDR/DRAM_D1', 76_000)]


def test_v7_build_takes_the_gap_layer_per_leg_and_adds_swap_vias(tmp_path, run_tool, capsys):
    legs = {'DRAM_D0': [['F', 10.0, 21.0, 10.0, 22.0], ['I4', 10.0, 22.0, 10.0, 23.0]], 'DRAM_D1': []}
    board, argv = inputs(tmp_path, legs, swapvias=[[10.0, 22.0, 'DRAM_D0'], [3.0, 3.0, 'DRAM_A3']])
    run_tool('tools/sat/build7.py', *argv)
    tracks, vias = summary(board)
    assert [t[0] for t in tracks if t[3][1] >= 21 * NM] == ['F.Cu', 'In4.Cu']
    assert [v[:2] for v in vias] == [('/DDR/DRAM_D0', (10 * NM, 21 * NM)), ('/DDR/DRAM_D0', (10 * NM, 22 * NM))]
    assert capsys.readouterr().out.split()[-1] == '2'


def test_output_path_is_confined(tmp_path, run_tool):
    _, argv = inputs(tmp_path, {'DRAM_D0': [], 'DRAM_D1': []})
    argv[-1] = '/etc/out.kicad_pcb'
    with pytest.raises(SystemExit, match='pathguard: refusing'):
        run_tool('tools/sat/build.py', *argv)


def test_satbuild_is_a_library(run_tool):
    with pytest.raises(SystemExit, match='run build.py'):
        run_tool('tools/sat/satbuild.py')
