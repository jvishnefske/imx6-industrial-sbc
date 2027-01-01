"""tools/pathguard.py: the input checks every fab/ and tools/ script runs on its command line and file contents.

No KiCad needed: plain python, files in pytest's tmp dir (inside the system temp dir, which pathguard allows).
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

MINIMAL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(MINIMAL / 'tools'))
import pathguard as pg

OUTSIDE = '/etc/hostname'      # exists on every Linux box, outside the checkout and the temp dir


def test_paths_inside_checkout_and_temp_dir_resolve(tmp_path):
    board = MINIMAL / 'rex.kicad_pcb'
    assert pg.path(board) == os.path.realpath(board)
    assert pg.path(tmp_path / 'new.json') == os.path.realpath(tmp_path / 'new.json')
    assert pg.directory(tmp_path) == os.path.join(os.path.realpath(tmp_path), '')
    assert pg.directory(pg.REPO) == os.path.join(pg.REPO, '')
    assert pg.directory(pg.TMP) == os.path.join(pg.TMP, '')


@pytest.mark.parametrize('bad', [OUTSIDE, '/', str(MINIMAL / '..' / '..' / 'x'), pg.TMP + '-sibling/x',
                                 pg.REPO + '-sibling/x'])
def test_paths_outside_are_refused(bad):
    with pytest.raises(SystemExit, match='pathguard: refusing'):
        pg.path(bad)
    with pytest.raises(SystemExit, match='pathguard: refusing'):
        pg.directory(bad)
    with pytest.raises(SystemExit, match='pathguard: refusing'):
        pg.read_text(bad)


def test_symlink_out_of_the_allowed_roots_is_refused(tmp_path):
    link = tmp_path / 'escape'
    link.symlink_to('/etc')
    with pytest.raises(SystemExit, match='pathguard: refusing'):
        pg.path(link / 'hostname')


def test_relative_paths_follow_the_working_directory(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert pg.path('out.json') == os.path.join(os.path.realpath(tmp_path), 'out.json')
    monkeypatch.chdir('/etc')
    with pytest.raises(SystemExit):
        pg.path('hostname')


def test_paths_are_absolute_so_never_an_option(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert pg.path('--nets').startswith('/')


def test_round_trips(tmp_path):
    pg.write_json(tmp_path / 'a.json', {'nets': {'DRAM_A0': [1, 2]}}, indent=1)
    assert pg.read_json(tmp_path / 'a.json') == {'nets': {'DRAM_A0': [1, 2]}}
    pg.write_text(tmp_path / 'b.txt', 'µ text\n')
    assert pg.read_text(tmp_path / 'b.txt') == 'µ text\n'
    pg.write_bytes(tmp_path / 'c.bin', b'\x00\xff')
    assert pg.read_bytes(tmp_path / 'c.bin') == b'\x00\xff'
    with pg.open_file(tmp_path / 'b.txt', 'a') as f:
        f.write('more\n')
    assert pg.read_text(tmp_path / 'b.txt').endswith('more\n')


def test_executables():
    launcher = MINIMAL / 'tools' / 'sat' / 'py_sat.sh'
    assert pg.executable(launcher) == os.path.realpath(launcher)
    with pytest.raises(SystemExit, match='not an executable file'):
        pg.executable(MINIMAL / 'tools' / 'pathguard.py')
    with pytest.raises(SystemExit, match='refusing executable'):
        pg.executable(OUTSIDE)


@pytest.mark.parametrize('ok', ['', 'DRAM_A0', 'DRAM_A0,DRAM_A1', 'DRAM_A0:4', '60', '0.5', '/U1/NET', '~{RESET}'])
def test_words_accepted(ok):
    assert pg.word(ok) == ok


@pytest.mark.parametrize('bad', ['-x', '--nets', '-5', 'a b', 'x;y', 'a\nb', '$(id)', '`id`', "a'b"])
def test_words_that_could_be_options_or_shell_are_refused(bad):
    with pytest.raises(SystemExit, match='refusing argument'):
        pg.word(bad)


def test_numbers_become_words():
    assert pg.word(60.0) == '60.0'
    with pytest.raises(SystemExit):
        pg.word(-1.0)


@pytest.mark.parametrize('v,want', [(0, 0), (3, 3), (5, 5), (3.0, 3)])
def test_bounded_accepts(v, want):
    assert pg.bounded(v, 0, 5) == want


@pytest.mark.parametrize('bad', [-1, 6, 2.5, True, '3', None, float('nan'), float('inf'), 10 ** 12])
def test_bounded_refuses(bad):
    with pytest.raises(ValueError):
        pg.bounded(bad, 0, 5)


class _FakePcbnew:
    """SaveBoard rewrites the project file, as KiCad does."""
    saved = []

    @classmethod
    def SaveBoard(cls, pcb, board, _aggressive):
        cls.saved.append((pcb, board))
        Path(pcb).write_text('board')
        Path(pcb[:-len('.kicad_pcb')] + '.kicad_pro').write_text('rewritten')


def test_save_board_keeps_project_file(tmp_path):
    pcb = tmp_path / 'x.kicad_pcb'
    pro = tmp_path / 'x.kicad_pro'
    pcb.write_text('old')
    pro.write_bytes(b'{"keep": 1}\n')
    pg.save_board(_FakePcbnew, str(pcb), 'B')
    assert pcb.read_text() == 'board'
    assert pro.read_bytes() == b'{"keep": 1}\n'
    assert _FakePcbnew.saved[-1] == (os.path.realpath(pcb), 'B')
    with pytest.raises(SystemExit, match='not a .kicad_pcb'):
        pg.save_board(_FakePcbnew, str(tmp_path / 'x.txt'), 'B')


def _run(script, *args):
    return subprocess.run([sys.executable, str(MINIMAL / 'tools' / script), *args], capture_output=True, text=True,
                          timeout=60)


def test_a_tool_refuses_an_outside_input():
    r = _run('bus/metrics.py', OUTSIDE)
    assert r.returncode != 0
    assert 'pathguard: refusing path' in r.stderr


def test_a_tool_refuses_an_outside_output(tmp_path):
    sol = tmp_path / 'sol.json'
    pg.write_json(sol, {'nets': {}})
    r = _run('bus/metrics.py', str(sol), '--json', OUTSIDE)
    assert r.returncode != 0
    assert 'pathguard: refusing path' in r.stderr


def test_paths_with_a_line_break_are_refused(tmp_path):
    """a name with a newline could split a command line or a log record: refused even inside the allowed roots"""
    with pytest.raises(SystemExit, match='not a plain absolute path'):
        pg.path(tmp_path / 'a\nb.json')
    with pytest.raises(SystemExit, match='not a plain absolute path'):
        pg.directory(tmp_path / 'a\nb')
