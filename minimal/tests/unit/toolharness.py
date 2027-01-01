"""Shared helpers of the unit tests: paths, JSON I/O and the stand-in for the CP-SAT child processes."""
import json
import os
import subprocess
from pathlib import Path

MINIMAL = Path(__file__).resolve().parents[2]
FAKES = Path(__file__).resolve().parent / 'fakes'
OUTSIDE = '/etc/hostname'      # exists on every Linux box, outside the checkout and the temp dir


def read_json(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def write_json(p, obj):
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(obj, f)
    return str(p)


class FakeSolver:
    """Stands in for `py_sat.sh solve_lat.py LAT OUT --nets A,B ... [--fix PIN] [--hint H]` child processes.

    decide(nets, opts) -> solution dict (written to OUT, exit 0, 'status OPTIMAL' on stderr) or None (no file,
    exit 1, 'status INFEASIBLE'). Every call is kept in .calls as (script name, positional args, options, env)."""

    def __init__(self, decide):
        self.decide = decide
        self.calls = []

    @staticmethod
    def parse(cmd):
        cmd = [str(c) for c in cmd]
        script = os.path.basename(cmd[1])
        pos, opts, i = [], {}, 2
        while i < len(cmd):
            if cmd[i].startswith('--'):
                if i + 1 < len(cmd) and not cmd[i + 1].startswith('--'):
                    opts[cmd[i][2:]] = cmd[i + 1]
                    i += 2
                else:
                    opts[cmd[i][2:]] = True
                    i += 1
            else:
                pos.append(cmd[i])
                i += 1
        return script, pos, opts

    def run(self, cmd, **kw):
        script, pos, opts = self.parse(cmd)
        self.calls.append((script, pos, opts, kw.get('env')))
        if script != 'solve_lat.py':
            return subprocess.CompletedProcess(cmd, 0, '', '')
        nets = [n for n in str(opts.get('nets', '')).split(',') if n]
        sol = self.decide(nets, opts)
        if sol is None:
            return subprocess.CompletedProcess(cmd, 1, '', 'status INFEASIBLE\n')
        write_json(pos[1], sol)
        return subprocess.CompletedProcess(cmd, 0, '', 'status OPTIMAL obj %s\n' % sol.get('obj'))

    def popen(self, cmd, **kw):
        result = self.run(cmd, **kw)

        class Done:
            returncode = result.returncode

            def wait(self):
                return result.returncode
        return Done()
