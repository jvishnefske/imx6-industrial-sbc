"""Owner rule 2026-11-30 (B8): every fitted resistor, capacitor and diode is a JLC BASIC part (not extended, not
preferred-extended), except the owner-accepted (ref, LCSC) pairs in ACCEPTED.

The library class is read from the checked-in table checklist/jlc_classes.csv (lcsc, class, stock, mpn, package,
description, refs, checked), generated from the JLC parts API by kopt-rs board/rex-complete
scripts/rex_complete/b8/jlc_class.py on the date in its 'checked' column - the test never touches the network; re-run the
generator when parts change (a code missing from the table fails as 'not in table').
Fitted = not DNP and placed by JLC (same rule as test_bom.py: U1 / U2, test points, fiducials, holes excluded).
"""
import csv
import re
from pathlib import Path

from test_bom import placed_by_jlc

TABLE = Path(__file__).parent / 'checklist' / 'jlc_classes.csv'
KINDS = re.compile(r'^(R|C|D)\d+$')
# Owner-accepted exceptions (extended parts kept on purpose): (ref, LCSC) -> reason
ACCEPTED = {
    # empty since B10 (2026-12-01): R256 -> 0R basic (C17168), D4 SMAJ15A -> PSM712-LF-T7 basic (C32677)
}


def load():
    with open(TABLE, newline='') as f:
        return {r['lcsc']: r for r in csv.DictReader(f)}


def test_bom_rcd_basic(board):
    """every fitted R / C / D has an LCSC number whose JLC class is basic"""
    cls = load()
    bad = []
    for c in sorted(board.comps.values(), key=lambda c: (c.ref[0], int(re.sub(r'\D', '', c.ref) or 0))):
        if not KINDS.match(c.ref) or not placed_by_jlc(c):
            continue
        code = (c.fields.get('LCSC') or '').strip()
        row = cls.get(code)
        if (c.ref, code) in ACCEPTED:
            continue
        if row is None:
            bad.append(f'{c.ref} {c.value}: {code or "no LCSC"} not in {TABLE.name}')
        elif row['class'] != 'base':
            bad.append(f'{c.ref} {c.value}: {code} {row["mpn"]} is {row["class"]} (checked {row["checked"]})')
    assert not bad, f'{len(bad)} fitted R/C/D not JLC basic:\n' + '\n'.join(bad)
