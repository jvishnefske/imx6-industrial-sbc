#!/usr/bin/env python3
"""JLCPCB CPL (pick and place) from the board: minimal/fab/rex-cpl-jlc.csv

  make_cpl.py [board.kicad_pcb]

kicad-cli exports positions (mm, both sides, DNP excluded); rows are renamed to JLC's columns
Designator, Mid X, Mid Y, Layer, Rotation. Same exclusions as the BOM: fiducials, mounting holes, test points,
J3, and U1/U2 (hand assembled). Rotations are KiCad's; JLC may need per-footprint offsets, which they show in
their placement preview: check it before ordering.
"""
import csv, glob, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKIP_PREFIX = ('FID', 'MH', 'TP')
SKIP_REFS = {'J3', 'U1', 'U2'}


def main():
    board = sys.argv[1] if len(sys.argv) > 1 else os.path.join(HERE, '..', 'rex.kicad_pcb')
    cli = os.environ.get('KICAD_CLI') or next(iter(sorted(glob.glob('/nix/store/*-kicad-10.*/bin/kicad-cli'))), '')
    if not cli:
        sys.exit('kicad-cli not found (set KICAD_CLI)')
    with tempfile.TemporaryDirectory() as t:
        raw = os.path.join(t, 'pos.csv')
        subprocess.run([cli, 'pcb', 'export', 'pos', '--format', 'csv', '--units', 'mm', '--side', 'both',
                        '--exclude-dnp', '-o', raw, board], check=True, capture_output=True)
        rows = list(csv.DictReader(open(raw)))
    out, sides = [], {}
    for r in rows:
        ref = r['Ref']
        if ref.startswith(SKIP_PREFIX) or ref in SKIP_REFS:
            continue
        layer = 'Top' if r['Side'].lower().startswith('top') else 'Bottom'
        sides[layer] = sides.get(layer, 0) + 1
        out.append({'Designator': ref, 'Mid X': f"{float(r['PosX']):.4f}mm", 'Mid Y': f"{float(r['PosY']):.4f}mm",
                    'Layer': layer, 'Rotation': f"{float(r['Rot']):g}"})
    with open(os.path.join(HERE, 'rex-cpl-jlc.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['Designator', 'Mid X', 'Mid Y', 'Layer', 'Rotation'])
        w.writeheader()
        w.writerows(out)
    print(f"rex-cpl-jlc.csv: {len(out)} parts {sides}")
    if sides.get('Bottom'):
        print('WARNING: bottom-side parts in the CPL (only U1/U2 should be on the bottom)')


if __name__ == '__main__':
    main()
