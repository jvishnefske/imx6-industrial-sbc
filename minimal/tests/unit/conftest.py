"""Unit tests of the board tools in fab/ and tools/ that run without KiCad.

The tools are command-line scripts. `run_tool` runs one in this process (so coverage sees it) the way
`python3 tools/x/y.py ARGS` would: sys.argv set, the script's own directory first on sys.path, __name__ ==
'__main__'. KiCad's pcbnew and the kopt library are replaced by the stand-ins in fakes/ (pcbnew records what a
tool adds to a board). `fake_solver` replaces the CP-SAT child processes the orchestration scripts start
(py_sat.sh solve_lat.py ...) with a python function (toolharness.FakeSolver), so their accept / block logic can be
checked exactly.
"""
import runpy
import subprocess
import sys

import pytest

from toolharness import FAKES, MINIMAL, FakeSolver

sys.path.insert(0, str(FAKES))
import pcbnew  # noqa: E402  (the fake, from fakes/)

assert pcbnew.__file__.startswith(str(FAKES)), 'a real pcbnew shadows the fake'


@pytest.fixture(autouse=True)
def _clean_boards():
    pcbnew.reset()
    yield
    pcbnew.reset()


@pytest.fixture
def run_tool(monkeypatch):
    """run_tool('tools/bus/metrics.py', 'sol.json', ...) -> the script's globals after it ran"""
    def run(rel, *args):
        script = MINIMAL / rel
        monkeypatch.setattr(sys, 'argv', [str(script), *map(str, args)])
        monkeypatch.setattr(sys, 'path', [str(script.parent), *sys.path])
        return runpy.run_path(str(script), run_name='__main__')
    return run


@pytest.fixture
def fake_solver(monkeypatch):
    def install(decide):
        s = FakeSolver(decide)
        monkeypatch.setattr(subprocess, 'run', s.run)
        monkeypatch.setattr(subprocess, 'Popen', s.popen)
        return s
    return install
