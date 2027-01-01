#!/usr/bin/env python3
"""JLCPCB CPL (pick and place) from the board: minimal/fab/rex-cpl-jlc.csv

  make_cpl.py [board.kicad_pcb] [--out-dir DIR]   (DIR holds make_bom.py's rex-bom-jlc.csv and gets the CPL
                                                  files; default minimal/fab)

kicad-cli exports positions (mm, both sides, DNP excluded); rows are renamed to JLC's columns
Designator, Mid X, Mid Y, Layer, Rotation. Same exclusions as the BOM: fiducials, mounting holes, test points,
J3, and U1/U2 (hand assembled).

KiCad's rotation and position are those of OUR footprint; JLC places THEIR (EasyEDA) footprint of the LCSC part,
whose zero orientation and origin often differ (SOT-23/SOIC pin 1, diode/LED polarity, connectors anchored on
pin 1 or the board edge). Each row is therefore corrected with jlc_align.fit() of our pads against the EasyEDA pads
(fab/easyeda_ref/lcsc/<LCSC>.kicad_mod, from fetch_easyeda.py): Rotation = KiCad + delta, Mid X/Y = the EasyEDA
origin. The corrections are listed in fab/rex-cpl-corrections.txt. Parts without an EasyEDA footprint, parts whose
pin 1 the fit cannot tell, and bottom-side parts are written uncorrected and reported: check those in JLC's preview.
"""
import argparse, csv, glob, math, os, subprocess, sys, tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SKIP_PREFIX = ('FID', 'MH', 'TP')
SKIP_REFS = {'J3', 'U1', 'U2'}
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(HERE, '..', 'tools'))
import jlc_align  # noqa: E402
import pathguard as pg


def lcsc_of(bom):
    with pg.open_file(bom, newline='') as f:
        return {ref: r['LCSC Part #'].strip() for r in csv.DictReader(f) for ref in r['Designator'].split(',')}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('board', nargs='?', default=os.path.join(HERE, '..', 'rex.kicad_pcb'))
    ap.add_argument('--out-dir', default=HERE, help='directory with rex-bom-jlc.csv, for the CPL files (default: minimal/fab)')
    a = ap.parse_args()
    board = pg.path(a.board)
    out_dir = pg.directory(a.out_dir)
    cli = os.environ.get('KICAD_CLI') or next(iter(sorted(glob.glob('/nix/store/*-kicad-10.*/bin/kicad-cli'))), '')
    if not cli:
        sys.exit('kicad-cli not found (set KICAD_CLI)')
    cli = pg.executable(cli)
    with tempfile.TemporaryDirectory() as t:
        raw = os.path.join(t, 'pos.csv')
        subprocess.run([cli, 'pcb', 'export', 'pos', '--format', 'csv', '--units', 'mm', '--side', 'both',
                        '--exclude-dnp', '-o', raw, board], check=True, capture_output=True)
        with open(raw, newline='') as f:
            rows = list(csv.DictReader(f))
    fps = jlc_align.board_footprints(pg.read_text(board))
    lcsc = lcsc_of(os.path.join(out_dir, 'rex-bom-jlc.csv'))
    out, sides, notes, review = [], {}, {}, []
    for r in rows:
        ref = r['Ref']
        if ref.startswith(SKIP_PREFIX) or ref in SKIP_REFS:
            continue
        layer = 'Top' if r['Side'].lower().startswith('top') else 'Bottom'
        sides[layer] = sides.get(layer, 0) + 1
        x, y, rot = float(r['PosX']), float(r['PosY']), float(r['Rot'])
        part = lcsc.get(ref, '')
        ee = os.path.join(HERE, 'easyeda_ref', 'lcsc', part + '.kicad_mod')
        lib = fps[ref][0] if ref in fps else '?'
        if layer != 'Top':
            review.append(f'{ref}: bottom side, not corrected')
        elif not part or not os.path.exists(ee):
            review.append(f'{ref}: no EasyEDA footprint for "{part}" ({lib}), KiCad rotation {rot:g} kept')
        else:
            f = jlc_align.fit(fps[ref][1], jlc_align.easyeda_pads(ee))
            if f.matched < min(f.n_ee, 2) or f.rms > jlc_align.TOL:
                review.append(f'{ref}: {part} pads do not fit {lib} ({f.matched}/{f.n_ee} pads), not corrected')
            else:
                # EasyEDA origin in board coordinates: t turned by the footprint rotation (file y is down, CPL y is up)
                c, s = math.cos(math.radians(rot)), math.sin(math.radians(rot))
                dx, dy = f.t[0] * c + f.t[1] * s, f.t[0] * s - f.t[1] * c
                if f.ambiguous:
                    review.append(f'{ref}: {part} on {lib} fits equally at another rotation (symmetric pads), '
                                  f'pin 1 not verified')
                if f.delta or math.hypot(dx, dy) > 0.005:
                    notes.setdefault((lib, part, f.delta, round(f.t[0], 2), round(f.t[1], 2)), []).append(ref)
                x, y, rot = x + dx, y + dy, rot + f.delta
        out.append({'Designator': ref, 'Mid X': f"{x:.4f}mm", 'Mid Y': f"{y:.4f}mm",
                    'Layer': layer, 'Rotation': f"{rot % 360:g}"})
    with pg.open_file(os.path.join(out_dir, 'rex-cpl-jlc.csv'), 'w', newline='') as f:
        w = csv.DictWriter(f, fieldnames=['Designator', 'Mid X', 'Mid Y', 'Layer', 'Rotation'])
        w.writeheader()
        w.writerows(out)
    with pg.open_file(os.path.join(out_dir, 'rex-cpl-corrections.txt'), 'w') as f:
        f.write('CPL corrections, KiCad footprint -> JLC (EasyEDA) footprint. rot: degrees CCW added; origin: EasyEDA origin in our footprint (mm)\n')
        for (lib, part, d, tx, ty), refs in sorted(notes.items()):
            f.write(f'{lib}  {part}  rot +{d}  origin ({tx:g}, {ty:g})  {",".join(refs)}\n')
        f.write('\nCheck in the JLC preview:\n' + ''.join(f'  {x}\n' for x in review))
    print(f"rex-cpl-jlc.csv: {len(out)} parts {sides}; {sum(len(v) for v in notes.values())} corrected "
          f"({len(notes)} footprint/part pairs, see rex-cpl-corrections.txt)")
    for x in review:
        print('  check:', x)
    if sides.get('Bottom'):
        print('WARNING: bottom-side parts in the CPL (only U1/U2 should be on the bottom)')


if __name__ == '__main__':
    main()
