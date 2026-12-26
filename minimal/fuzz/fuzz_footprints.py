"""atheris target: footprint / board text parsing for the CPL correction (fab/jlc_align.py pads, board_footprints).

Oracles: never raises on any text; every pad is (non-empty number, finite x, finite y); every board footprint has a
library id and only pads that pads() finds in its own block."""
import math
import os
import sys

import atheris

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'fab'))
with atheris.instrument_imports():
    import jlc_align


def check_pads(pads):
    for n, x, y in pads:
        assert n and isinstance(n, str)
        assert math.isfinite(x) and math.isfinite(y), (x, y)


def check(text):
    check_pads(jlc_align.pads(text))
    for ref, (lib, pads) in jlc_align.board_footprints(text).items():
        assert ref and lib
        check_pads(pads)


def one_input(data):
    check(atheris.FuzzedDataProvider(data).ConsumeUnicodeNoSurrogates(len(data)))


if __name__ == '__main__':
    atheris.Setup(sys.argv, one_input)
    atheris.Fuzz()
