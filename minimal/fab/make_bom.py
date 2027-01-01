#!/usr/bin/env python3
"""JLCPCB BOM from the schematic: minimal/fab/rex-bom-jlc.csv (+ rex-bom-hand-assembled.csv).

  make_bom.py [--out-dir DIR]   (kicad-cli: $KICAD_CLI, else a KiCad 10 kicad-cli in /nix/store;
                                 the CSVs go to DIR, default minimal/fab)

kicad-cli exports the BOM grouped by Value/Footprint/LCSC with DNP parts excluded. Board features with no part
(fiducials, mounting holes, test points, the J3 Tag-Connect pad pattern) are dropped; U1/U2 (bottom BGAs, hand
assembled by the owner) go to the hand-assembled list. Lines without an LCSC number are reported (exit 0).
"""
import argparse, csv, glob, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SCH = os.path.join(HERE, '..', 'rex.kicad_sch')
SKIP_PREFIX = ('FID', 'MH', 'TP')
SKIP_REFS = {'J3'}
HAND = {'U1', 'U2'}
FIELDS = ['Comment', 'Designator', 'Footprint', 'LCSC Part #', 'Qty']
sys.path.insert(0, os.path.join(HERE, '..', 'tools'))
import pathguard as pg


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--out-dir', default=HERE, help='directory for the BOM CSVs (default: minimal/fab)')
    out_dir = pg.directory(ap.parse_args().out_dir)
    cli = os.environ.get('KICAD_CLI') or next(iter(sorted(glob.glob('/nix/store/*-kicad-10.*/bin/kicad-cli'))), '')
    if not cli:
        sys.exit('kicad-cli not found (set KICAD_CLI)')
    cli = pg.executable(cli)
    with tempfile.TemporaryDirectory() as t:
        raw = os.path.join(t, 'bom.csv')
        subprocess.run([cli, 'sch', 'export', 'bom', '--exclude-dnp',
                        '--fields', 'Value,Reference,Footprint,LCSC,${QUANTITY}',
                        '--labels', ','.join(FIELDS), '--group-by', 'Value,Footprint,LCSC',
                        '--ref-range-delimiter', '', '--sort-field', 'Reference', '-o', raw, SCH],
                       check=True, capture_output=True)
        with open(raw, newline='') as f:
            rows = list(csv.DictReader(f))
    jlc, hand = [], []
    for r in rows:
        refs = r['Designator'].split(',')
        if all(x.startswith(SKIP_PREFIX) for x in refs) or set(refs) <= SKIP_REFS:
            continue
        (hand if set(refs) <= HAND else jlc).append(r)
    for name, rs in (('rex-bom-jlc.csv', jlc), ('rex-bom-hand-assembled.csv', hand)):
        with pg.open_file(os.path.join(out_dir, name), 'w', newline='') as f:
            w = csv.DictWriter(f, fieldnames=FIELDS, quoting=csv.QUOTE_ALL)
            w.writeheader()
            w.writerows(rs)
    print(f"rex-bom-jlc.csv: {len(jlc)} lines, {sum(int(r['Qty']) for r in jlc)} parts; "
          f"hand-assembled: {', '.join(r['Designator'] for r in hand)}")
    missing = [r['Designator'] for r in jlc if not r['LCSC Part #'].strip()]
    if missing:
        print('no LCSC number:', '; '.join(missing))


if __name__ == '__main__':
    main()
