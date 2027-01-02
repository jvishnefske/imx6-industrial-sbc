"""tools/periph/sheetedit.py: the schematic edit helpers that motor_trim.py and motor_fpc.py share (library symbol
lookup and embedding, sheet path, #PWR numbering, placing a symbol with a label / power symbol / no-connect at
each pin, deleting s-expression spans). The KiCad symbol libraries are small files written to tmp_path."""
import sys

import pytest

from toolharness import MINIMAL

sys.path.insert(0, str(MINIMAL / 'tools' / 'periph'))
import sch  # noqa: E402
import sheetedit  # noqa: E402

DEVICE = '''(kicad_symbol_lib
\t(version 20241209)
\t(symbol "R"
\t\t(pin_numbers (hide yes))
\t\t(property "Reference" "R" (at 2.032 0 90))
\t\t(symbol "R_0_1"
\t\t\t(rectangle (start -1.016 -2.54) (end 1.016 2.54))
\t\t)
\t\t(symbol "R_1_1"
\t\t\t(pin passive line (at 0 3.81 270) (length 1.27) (name "~") (number "1"))
\t\t\t(pin passive line (at 0 -3.81 90) (length 1.27) (name "~") (number "2"))
\t\t)
\t)
\t(symbol "Q"
\t\t(symbol "Q_1_1"
\t\t\t(pin passive line (at -5.08 0 0) (length 2.54) (name "G") (number "1"))
\t\t\t(pin passive line (at 2.54 5.08 270) (length 2.54) (name "D") (number "2"))
\t\t\t(pin passive line (at 2.54 -5.08 90) (length 2.54) (name "S") (number "3"))
\t\t)
\t\t(symbol "Q_2_1"
\t\t\t(pin passive line (at 9 9 0) (length 2.54) (name "X") (number "9"))
\t\t)
\t)
)
'''
POWER = '''(kicad_symbol_lib
\t(symbol "GND"
\t\t(power)
\t\t(symbol "GND_0_1"
\t\t\t(polyline (pts (xy 0 0) (xy 0 -1.27)))
\t\t)
\t\t(symbol "GND_1_1"
\t\t\t(pin power_in line (at 0 0 270) (length 0) (name "GND") (number "1"))
\t\t)
\t)
)
'''
SHEET = '''(kicad_sch
\t(version 20250114)
\t(lib_symbols
\t)
\t(symbol
\t\t(lib_id "power:GND")
\t\t(property "Reference" "#PWR07" (at 0 0 0))
\t\t(instances
\t\t\t(project "rex"
\t\t\t\t(path "/0b5f/c21a"
\t\t\t\t\t(reference "#PWR07")
\t\t\t\t)
\t\t\t)
\t\t)
\t)
\t(symbol (property "Reference" "#PWR012" (at 0 0 0)))
)
'''


@pytest.fixture
def libs(tmp_path, monkeypatch):
    (tmp_path / 'Device.kicad_sym').write_text(DEVICE, encoding='utf-8')
    (tmp_path / 'power.kicad_sym').write_text(POWER, encoding='utf-8')
    monkeypatch.setattr(sheetedit, 'SY', str(tmp_path) + '/')


def test_lib_embeds_the_symbol_under_its_library_id_and_lists_unit_1_pins(libs):
    blk, pins = sheetedit.lib('Device:Q')
    assert blk.startswith('(symbol "Device:Q"')
    assert '(symbol "Q_1_1"' in blk
    assert pins == [('1', -5.08, 0.0, 0.0), ('2', 2.54, 5.08, 270.0), ('3', 2.54, -5.08, 90.0)]
    with pytest.raises(KeyError):
        sheetedit.lib('Device:C')


def test_add_libsym_inserts_once_into_lib_symbols(libs):
    blk, _ = sheetedit.lib('Device:R')
    once = sheetedit.add_libsym(SHEET, 'Device:R', blk)
    assert once.count('(symbol "Device:R"') == 1
    assert once.index('(symbol "Device:R"') > once.index('(lib_symbols')
    assert sheetedit.add_libsym(once, 'Device:R', blk) == once
    root, _ = sch.parse_top(once)
    assert [sch.unq(s[1]) for s in sch.find(sch.first(root, 'lib_symbols'), 'symbol')] == ['Device:R']


def test_sheet_path_and_power_numbering():
    assert sheetedit.sheet_path(SHEET) == '/0b5f/c21a'
    assert sheetedit.max_pwr(SHEET) == 12
    assert sheetedit.max_pwr('(kicad_sch)') == 0


def test_place_puts_a_label_power_symbol_or_no_connect_at_every_pin(libs):
    pwr = [40]
    text, need = sheetedit.place('Device:Q', 'Q7', 'AO3400', 'Package_TO_SOT_SMD:SOT-23', 100.0, 50.0,
                                 {'1': 'L:MOT_GATE', '2': 'G:MOT_OUT', '3': 'P:power:GND'}, '/0b5f/c21a', pwr,
                                 lcsc='C20917', dnp=True)
    assert sorted(need) == ['Device:Q', 'power:GND']
    assert pwr == [41]
    root, _ = sch.parse_top('(kicad_sch\n' + text + ')')
    syms = sch.find(root, 'symbol')
    assert [sch.prop(s, 'Reference') for s in syms] == ['Q7', '#PWR040']
    q = syms[0]
    assert sch.prop(q, 'LCSC') == 'C20917'
    assert sch.first(q, 'dnp')[1] == 'yes'
    assert sch.first(syms[1], 'in_bom')[1] == 'no'
    # pin positions: symbol origin + (px, -py); labels point away from the body
    label = sch.first(root, 'label')
    assert (sch.unq(label[1]), label[2][1:]) == ('MOT_GATE', ['94.92', '50', '180'])
    glabel = sch.first(root, 'global_label')
    assert (sch.unq(glabel[1]), sch.first(glabel, 'at')[1:]) == ('MOT_OUT', ['102.54', '44.92', '90'])
    assert sch.first(syms[1], 'at')[1:3] == ['102.54', '55.08']
    assert sch.find(root, 'no_connect') == []

    text, _ = sheetedit.place('Device:R', 'R9', '10k', '', 0.0, 0.0, {'1': 'NC', '2': 'NC'}, '/p', [1])
    root, _ = sch.parse_top('(kicad_sch\n' + text + ')')
    assert [n[1][1:] for n in sch.find(root, 'no_connect')] == [['0', '-3.81'], ['0', '3.81']]


def test_delete_spans_removes_blocks_with_their_indent_and_newline():
    root, spans = sch.parse_top(SHEET)
    sym_spans = [(s, e) for node, s, e in spans if node[0] == 'symbol']
    out = sheetedit.delete_spans(SHEET, sym_spans + sym_spans[:1])      # a repeated span is deleted once
    assert out == '(kicad_sch\n\t(version 20250114)\n\t(lib_symbols\n\t)\n)\n'
    sch.parse_top(out)


def test_magjack_refuses_a_sheet_that_is_already_swapped(run_tool):
    """periph/magjack.py edits sheet [13] in place; its guard stops it once T1 (the discrete transformer) is gone"""
    sheet = MINIMAL / '[13] - ETHERNET PHY-SchDoc.kicad_sch'
    before = sheet.read_bytes()
    with pytest.raises(AssertionError, match='already swapped'):
        run_tool('tools/periph/magjack.py')
    assert sheet.read_bytes() == before
