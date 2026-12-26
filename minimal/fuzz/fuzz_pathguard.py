"""atheris target: the input guards of the board tools (tools/pathguard.py).

Security oracles: path()/directory() either refuse with SystemExit or return an absolute path inside the checkout
or the temp dir; word() either refuses or returns its input unchanged, which never starts with '-' and holds no
whitespace or shell metacharacter; bounded() returns an int inside the range or raises ValueError."""
import os
import sys

import atheris

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools'))
with atheris.instrument_imports():
    import pathguard as pg

SHELL = set(' \t\n\r\x0b\x0c;&|$`\'"<>()*?[]!#\\')


def check_path(p):
    for fn in (pg.path, pg.directory):
        try:
            full = fn(p)
        except (SystemExit, ValueError, OSError):
            continue                       # refused; ValueError: NUL byte, OSError: name too long
        assert full.startswith(pg.ROOTS), (p, full)
        bare = full[:-1] if fn is pg.directory else full
        assert bare == os.path.realpath(bare), (p, full)


def check_word(s):
    try:
        w = pg.word(s)
    except SystemExit:
        return
    assert w == s and not w.startswith('-') and not SHELL & set(w), s


def check_bounded(v, lo, hi):
    try:
        n = pg.bounded(v, lo, hi)
    except ValueError:
        return
    assert isinstance(n, int) and lo <= n <= hi and n == v


def one_input(data):
    fdp = atheris.FuzzedDataProvider(data)
    s = fdp.ConsumeUnicodeNoSurrogates(fdp.ConsumeIntInRange(0, 300))
    check_path(s)
    check_path(os.path.join(pg.TMP, s))
    check_path(os.path.join(pg.REPO, s))
    check_word(s)
    lo = fdp.ConsumeIntInRange(-1000, 1000)
    hi = lo + fdp.ConsumeIntInRange(0, 1000)
    check_bounded(fdp.ConsumeRegularFloat() if fdp.ConsumeBool() else fdp.ConsumeIntInRange(-3000, 3000), lo, hi)


if __name__ == '__main__':
    atheris.Setup(sys.argv, one_input)
    atheris.Fuzz()
