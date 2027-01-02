"""Regression tests for the text parsers the fuzz targets (minimal/fuzz/) exercise: the schematic s-expression
reader (tools/periph/sch.py) and the footprint pad reader of the CPL correction (fab/jlc_align.py)."""
import sys
from pathlib import Path

import pytest

MINIMAL = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(MINIMAL / 'tools' / 'periph'))
sys.path.insert(0, str(MINIMAL / 'fab'))
import jlc_align
import sch
import schlib


def test_prop_reads_a_symbol_property_and_none_when_absent():
    root, _ = sch.parse_top('(kicad_sch (symbol (property "Reference" "R1") (property "Value" "10k")))')
    sym = sch.first(root, 'symbol')
    assert sch.prop(sym, 'Value') == '10k'
    assert sch.prop(sym, 'Footprint') is None


def test_parse_top_spans():
    text = '(kicad_sch (version 1) (symbol "R1" (at 1 2)))'
    root, spans = sch.parse_top(text)
    assert root[0] == 'kicad_sch'
    assert [text[s:e] for _, s, e in spans] == ['(version 1)', '(symbol "R1" (at 1 2))']
    assert schlib.block_span(text, spans[1][1]) == spans[1][2]


@pytest.mark.parametrize('bad', ['', 'abc', ')', '(a))', '(a (b)', '(((', '"(" ")"'])
def test_parse_top_refuses_malformed_text(bad):
    # found by fuzz_sexpr: these used to end in IndexError (or silently drop an unclosed list)
    with pytest.raises(ValueError):
        sch.parse_top(bad)


def test_pads_reads_kicad_decimals():
    txt = '(pad "1" smd rect (at -1.27 0.5) (size 1 1))\n(pad 2 thru_hole circle (at .5 3 90) (size 1 1))'
    assert jlc_align.pads(txt) == [('1', -1.27, 0.5), ('2', 0.5, 3.0)]


@pytest.mark.parametrize('bad', ['(pad "1" smd rect (at - 1))', '(pad "1" smd rect (at 1.2.3 4))',
                                 '(pad "1" smd rect (at 1 2-3))', '(pad "1" smd rect (at . 1))'])
def test_pads_skips_malformed_numbers(bad):
    # found by fuzz_footprints: a coordinate the number pattern let through used to raise ValueError in float()
    assert jlc_align.pads(bad) == []


def test_board_footprints_on_malformed_text():
    assert jlc_align.board_footprints('\n\t(footprint "x"\n\t)') == {}
    assert jlc_align.board_footprints('\n\t(footprint "lib:fp" (property "Reference" "R1")\n'
                                      '(pad "1" smd rect (at 1 -2))\n\t)') == {'R1': ('lib:fp', [('1', 1.0, -2.0)])}
