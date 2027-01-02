#!/usr/bin/env python3
"""Fetch the EasyEDA (= JLCPCB assembly library) footprint of every LCSC part in the BOM.

  fetch_easyeda.py [--force]        -> fab/easyeda_ref/lcsc/<LCSC>.kicad_mod

JLC's placement machine data and their order-page preview use the EasyEDA footprint of the LCSC part: its origin
is where "Mid X/Mid Y" lands and its drawn orientation is "Rotation 0". make_cpl.py compares these footprints with
ours to derive the per-part rotation and origin correction. Needs easyeda2kicad (pip) and network; uses the
lceda.cn mirror (easyeda.com answers with a bot challenge). Files are cached; run after the BOM changes.
"""
import csv, os, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, 'easyeda_ref', 'lcsc')


def main():
    import easyeda2kicad.easyeda.easyeda_api as api
    from easyeda2kicad.easyeda.easyeda_importer import EasyedaFootprintImporter
    from easyeda2kicad.kicad.export_kicad_footprint import ExporterFootprintKicad
    api.API_ENDPOINT = 'https://lceda.cn/api/products/{lcsc_id}/components?version=6.4.19.5'
    force = '--force' in sys.argv
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(HERE, 'rex-bom-jlc.csv'), newline='') as f:
        ids = sorted({r['LCSC Part #'].strip() for r in csv.DictReader(f)} - {''})
    bad = []
    for i in ids:
        dst = os.path.join(OUT, i + '.kicad_mod')
        if os.path.exists(dst) and not force:
            continue
        try:
            cad = api.EasyedaApi().get_cad_data_of_component(lcsc_id=i)
            fp = EasyedaFootprintImporter(easyeda_cp_cad_data=cad).get_footprint()
            ExporterFootprintKicad(footprint=fp).export(footprint_full_path=dst, model_3d_path='')
            print(i, fp.info.name)
        except Exception as e:  # noqa: BLE001  (report and carry on: one bad part must not stop the rest)
            bad.append(i)
            print(i, 'FAILED', type(e).__name__, e)
        time.sleep(0.3)
    print(f'{len(ids)} parts, {len(bad)} failed', ' '.join(bad))
    return 1 if bad else 0


if __name__ == '__main__':
    sys.exit(main())
