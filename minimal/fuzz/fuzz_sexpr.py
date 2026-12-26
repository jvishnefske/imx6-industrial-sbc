"""atheris target: the KiCad s-expression reader used by the schematic tools (tools/periph/sch.py parse_top, unq;
tools/periph/schlib.py block_span).

Oracles: malformed text raises ValueError (nothing else); every top-level span re-parses to the node it came
from; block_span() of each top-level '(' ends exactly at that span's end."""
import os
import sys

import atheris

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'tools', 'periph'))
with atheris.instrument_imports():
    import sch
    import schlib


def check(text):
    try:
        root, spans = sch.parse_top(text)
    except ValueError:
        return
    assert isinstance(root, list)
    for node, start, end in spans:
        assert text[start] == '(' and text[end - 1] == ')', (start, end)
        again, _ = sch.parse_top(text[start:end])
        assert again == node, (again, node)
        assert schlib.block_span(text, start) == end
        for tok in node:
            if isinstance(tok, str):
                sch.unq(tok)


def one_input(data):
    check(atheris.FuzzedDataProvider(data).ConsumeUnicodeNoSurrogates(len(data)))


if __name__ == '__main__':
    atheris.Setup(sys.argv, one_input)
    atheris.Fuzz()
