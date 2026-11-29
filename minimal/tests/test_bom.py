"""BOM completeness for JLCPCB SMT assembly (Plan 2026-11-29, B4).

Every fitted part that JLC places carries an LCSC part number (field "LCSC", "C" + digits) in the schematic, and the
board footprint carries the same number. Not checked here: stock and basic/extended class (they change daily; see
checklist/bom_check.md for the 2026-11-29 snapshot).

Excluded (not placed by JLC):
  * DNP parts;
  * U1 (i.MX6 BGA) and U2 (DDR3 BGA): bottom side, hand-assembled (owner decision);
  * bare-copper footprints: test points (TP*), fiducials (FID*), mounting holes (MH*), the Tag-Connect TC2050 pad
    footprint (J3, a cable lands on it, nothing is soldered).
"""
import re

HAND_ASSEMBLED = {'U1', 'U2'}
BARE_KINDS = {'TP', 'FID', 'MH'}
BARE_FOOTPRINT = re.compile(r'Tag-Connect')
LCSC_RE = re.compile(r'^C\d+$')


def placed_by_jlc(c):
    return not (c.dnp or c.ref in HAND_ASSEMBLED or c.kind in BARE_KINDS or BARE_FOOTPRINT.search(c.footprint))


def test_bom_lcsc_field_present(board):
    """every JLC-placed part has a well-formed LCSC number in the schematic"""
    bad = [f'{c.ref} ({c.value}, {c.footprint.split(":")[-1]}): LCSC {c.fields.get("LCSC")!r}'
           for c in sorted(board.comps.values(), key=lambda c: c.ref)
           if placed_by_jlc(c) and not LCSC_RE.match((c.fields.get('LCSC') or '').strip())]
    assert not bad, f'{len(bad)} fitted parts without an LCSC number:\n' + '\n'.join(bad)


def test_bom_lcsc_matches_board(board, pcb):
    """the footprint LCSC field equals the schematic one (fab outputs are generated from the board)"""
    bad = []
    for c in board.comps.values():
        if not placed_by_jlc(c) or c.ref not in pcb.fp:
            continue
        want = (c.fields.get('LCSC') or '').strip()
        got = (pcb.fp[c.ref].get('fields', {}).get('LCSC') or '').strip()
        if want and got != want:
            bad.append(f'{c.ref}: schematic {want!r}, board {got!r}')
    assert not bad, '\n'.join(bad)


def test_bom_only_hand_parts_on_bottom(board, pcb):
    """JLC assembles the top side only: every JLC-placed part is on F.Cu"""
    bad = [r for r, f in pcb.fp.items() if r in board.comps and placed_by_jlc(board.comps[r]) and f.get('side') == 'B']
    assert not bad, f'JLC-placed parts on the bottom: {sorted(bad)}'
