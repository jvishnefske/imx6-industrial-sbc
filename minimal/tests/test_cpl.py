"""CPL rotation / origin correction (fab/jlc_align.py, used by fab/make_cpl.py): JLC places its own (EasyEDA)
footprint of the LCSC part, so every corrected row must put the EasyEDA pads on our pads, same pin on same pin.
No network: uses the cached footprints in fab/easyeda_ref/lcsc/ (fab/fetch_easyeda.py).
"""
import csv
import sys

import pytest
from pathlib import Path

FAB = Path(__file__).parent.parent / 'fab'
sys.path.insert(0, str(FAB))
import jlc_align  # noqa: E402

SOT23 = [('1', -0.94, -0.95), ('2', -0.94, 0.95), ('3', 0.94, 0.0)]


def turned(pads, deg, dx=0.0, dy=0.0):
    return [(n, jlc_align.ccw(x, y, deg)[0] + dx, jlc_align.ccw(x, y, deg)[1] + dy) for n, x, y in pads]


def test_fit_recovers_rotation_and_origin():
    """ours = EasyEDA turned by d and shifted: fit returns d and the shift"""
    for d in (0, 90, 180, 270):
        f = jlc_align.fit(turned(SOT23, d, 0.3, -1.2), SOT23)
        assert (f.delta, round(f.t[0], 3), round(f.t[1], 3), f.ambiguous) == (d, 0.3, -1.2, False)


def test_fit_two_pin_polarity():
    """a two-pad part is not ambiguous: pad numbers give the polarity"""
    led = [('1', -0.8, 0.0), ('2', 0.8, 0.0)]
    f = jlc_align.fit(led, turned(led, 180))
    assert (f.delta, f.ambiguous) == (180, False)


def test_every_bom_part_fits_its_jlc_footprint():
    """each placed part: all EasyEDA pads land on our pads; only the listed parts may lack a footprint / pin check"""
    if not (FAB / 'rex-bom-jlc.csv').exists():
        pytest.skip('fab/rex-bom-jlc.csv not generated (just bom)')
    board = (FAB.parent / 'rex.kicad_pcb').read_text()
    fps = jlc_align.board_footprints(board)
    no_footprint, unverified, bad = [], [], []
    with open(FAB / 'rex-bom-jlc.csv', newline='') as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        ee = FAB / 'easyeda_ref' / 'lcsc' / (r['LCSC Part #'] + '.kicad_mod')
        for ref in r['Designator'].split(','):
            if not ee.exists():
                no_footprint.append(ref)
                continue
            f = jlc_align.fit(fps[ref][1], jlc_align.easyeda_pads(ee))
            if f.matched < f.n_ee or f.rms > 0.6:
                bad.append((ref, f))
            if f.ambiguous:
                unverified.append(ref)
    assert not bad, bad
    assert no_footprint == ['U10'], no_footprint      # C637012 has no EasyEDA footprint: check in JLC's preview
    assert unverified == ['SW1'], unverified          # tact switch, symmetric under 180
