"""Input guards shared by the board tools (fab/ and tools/**).

The tools take file names, net lists and numbers from the command line and from JSON files written by other
tools. Before any of that reaches open(), os.* or a subprocess, it goes through one of these checks:

* Files and directories must resolve (symlinks followed) inside this checkout or the system temporary directory
  (tempfile.gettempdir(), i.e. $TMPDIR or /tmp). Anything else is refused with SystemExit, so a stray or crafted
  argument cannot read or overwrite files elsewhere on the machine. Scratch directories (WORK=...) go under the
  checkout or under the temp dir.
* Executables (kicad-cli, the py_sat.sh / kpy_geo.sh launchers) must resolve inside the checkout, the nix store or
  the usual system install prefixes, and be executable.
* Command-line words and file names that are passed on to another tool must match a strict pattern (a plain word
  that does not start with '-', or an absolute path), so they can never be read as an extra option.
* Integers read from files that bound a loop must lie in a stated range.

Import from a script with   sys.path.insert(0, <dir of this file>); import pathguard as pg
"""
import json
import math
import os
import re
import tempfile

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
TMP = os.path.realpath(tempfile.gettempdir())
ROOTS = (os.path.join(REPO, ''), os.path.join(TMP, ''))
EXE_ROOTS = ROOTS + ('/nix/store/', '/run/current-system/sw/', '/usr/bin/', '/usr/local/bin/', '/opt/',
                     '/Applications/')
ABS = re.compile(r'/[^\x00\n]*')
WORD = re.compile(r'(?:[A-Za-z0-9_.:+/~{}][A-Za-z0-9_.:+,/~{}\-]*)?')


def _outside(what, value):
    return SystemExit(f'pathguard: refusing {what} outside {REPO} and {TMP}: {value!r}')


def path(p):
    """Absolute, symlink-free path of p; SystemExit unless it lies inside the checkout or the temp dir.

    The result is absolute, so it is also safe to hand to another program: it can never be read as an option."""
    full = os.path.realpath(os.fspath(p))
    if not full.startswith(ROOTS):
        raise _outside('path', p)
    if not ABS.fullmatch(full):
        raise SystemExit(f'pathguard: not a plain absolute path: {p!r}')
    return full


def directory(p):
    """Like path() for a directory: the result ends with os.sep. The checkout or temp dir itself is allowed."""
    full = os.path.join(os.path.realpath(os.fspath(p)), '')
    if not full.startswith(ROOTS):
        raise _outside('directory', p)
    if not ABS.fullmatch(full):
        raise SystemExit(f'pathguard: not a plain absolute path: {p!r}')
    return full


def executable(p):
    """Resolved path of an executable inside the checkout, the nix store or a system prefix."""
    full = os.path.realpath(os.fspath(p))
    if not full.startswith(EXE_ROOTS):
        raise SystemExit(f'pathguard: refusing executable outside {", ".join(EXE_ROOTS)}: {p!r}')
    if not (os.path.isfile(full) and os.access(full, os.X_OK)):
        raise SystemExit(f'pathguard: not an executable file: {p!r}')
    return full


def word(s):
    """s if it is a plain word (net list, number, NET:4, ...) that cannot start an option; else SystemExit."""
    s = str(s)
    if not WORD.fullmatch(s):
        raise SystemExit(f'pathguard: refusing argument {s!r} (allowed: letters, digits and _.:+,/~{{}}-, '
                         'not starting with -)')
    return s


def bounded(v, lo, hi):
    """int(v) if lo <= v <= hi (bools refused); else ValueError. For loop bounds read from files."""
    if isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or v != int(v):
        raise ValueError(f'pathguard: expected an integer in [{lo}, {hi}], got {v!r}')
    n = int(v)
    if n < lo or n > hi:
        raise ValueError(f'pathguard: {n} outside [{lo}, {hi}]')
    return n


def open_file(p, mode='r', **kw):
    """open() of a confined path; text modes default to UTF-8."""
    full = os.path.realpath(os.fspath(p))
    if not full.startswith(ROOTS):
        raise _outside('path', p)
    if 'b' not in mode:
        kw.setdefault('encoding', 'utf-8')
    return open(full, mode, **kw)


def read_text(p):
    with open_file(p) as f:
        return f.read()


def write_text(p, text):
    with open_file(p, 'w') as f:
        f.write(text)


def read_bytes(p):
    with open_file(p, 'rb') as f:
        return f.read()


def write_bytes(p, data):
    with open_file(p, 'wb') as f:
        f.write(data)


def read_json(p):
    with open_file(p) as f:
        return json.load(f)


def write_json(p, obj, **kw):
    with open_file(p, 'w') as f:
        json.dump(obj, f, **kw)


def save_board(pcbnew, pcb, board):
    """pcbnew.SaveBoard(pcb, board), keeping the .kicad_pro next to it byte for byte (SaveBoard rewrites it)."""
    pcb = path(pcb)
    if not pcb.endswith('.kicad_pcb'):
        raise SystemExit(f'pathguard: not a .kicad_pcb file: {pcb!r}')
    pro = pcb[:-len('.kicad_pcb')] + '.kicad_pro'
    keep = read_bytes(pro)
    pcbnew.SaveBoard(pcb, board, True)
    write_bytes(pro, keep)
