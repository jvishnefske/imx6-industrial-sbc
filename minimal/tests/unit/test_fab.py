"""fab/make_bom.py and fab/make_cpl.py: the JLCPCB BOM and CPL files built from kicad-cli's exports.

kicad-cli is replaced by a small script (fake_kicad_cli) that records its arguments and writes the export a test
chose, so the tools' filtering, grouping and EasyEDA rotation / origin corrections are checked exactly. make_cpl runs
on the real minimal/rex.kicad_pcb and the cached EasyEDA footprints in fab/easyeda_ref/lcsc/."""
import csv
import os
import stat

import pytest

from toolharness import MINIMAL

BOM_FIELDS = ['Comment', 'Designator', 'Footprint', 'LCSC Part #', 'Qty']
POS_FIELDS = ['Ref', 'Val', 'Package', 'PosX', 'PosY', 'Rot', 'Side']

FAKE_CLI = '''#!/usr/bin/env python3
import os, shutil, sys
with open(os.environ['FAKE_KICAD_LOG'], 'a', encoding='utf-8') as f:
    f.write('\\t'.join(sys.argv[1:]) + '\\n')
shutil.copy(os.environ['FAKE_KICAD_CSV'], sys.argv[sys.argv.index('-o') + 1])
'''


def write_csv(path, fields, rows):
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    return path


def read_csv(path):
    with open(path, newline='', encoding='utf-8') as f:
        return list(csv.DictReader(f))


@pytest.fixture
def fake_kicad_cli(tmp_path, monkeypatch):
    """fake_kicad_cli(fields, rows) -> file that collects the fake's argument lists (one tab-joined line per call)"""
    def install(fields, rows):
        cli = tmp_path / 'kicad-cli'
        cli.write_text(FAKE_CLI, encoding='utf-8')
        cli.chmod(cli.stat().st_mode | stat.S_IXUSR)
        log = tmp_path / 'kicad-cli.log'
        monkeypatch.setenv('KICAD_CLI', str(cli))
        monkeypatch.setenv('FAKE_KICAD_LOG', str(log))
        monkeypatch.setenv('FAKE_KICAD_CSV', str(write_csv(tmp_path / 'export.csv', fields, rows)))
        return log
    return install


def bom_row(refs, comment='10k', footprint='R_0402_1005Metric', lcsc='C25744', qty=None):
    return {'Comment': comment, 'Designator': refs, 'Footprint': footprint, 'LCSC Part #': lcsc,
            'Qty': str(qty or len(refs.split(',')))}


def test_bom_drops_board_features_and_splits_off_the_hand_assembled_bgas(tmp_path, run_tool, fake_kicad_cli, capsys):
    log = fake_kicad_cli(BOM_FIELDS, [
        bom_row('R1,R2,R3'),
        bom_row('C1', comment='100n', footprint='C_0402_1005Metric', lcsc=' '),       # no LCSC number: reported
        bom_row('FID1,FID2,FID3', comment='Fiducial', lcsc=''),
        bom_row('MH1,MH2', comment='MountingHole', lcsc=''),
        bom_row('TP1', comment='TestPoint', lcsc=''),
        bom_row('J3', comment='TC2030', lcsc=''),                                       # Tag-Connect pad pattern
        bom_row('U1', comment='MCIMX6Q', footprint='BGA-624', lcsc='C123'),
        bom_row('U2', comment='DDR3', footprint='BGA-96', lcsc='C456'),
        bom_row('J3,J4', comment='Header', lcsc='C789'),                                # J4 is a real part
    ])
    out = tmp_path / 'fab'
    out.mkdir()
    run_tool('fab/make_bom.py', '--out-dir', out)
    jlc = read_csv(out / 'rex-bom-jlc.csv')
    assert [r['Designator'] for r in jlc] == ['R1,R2,R3', 'C1', 'J3,J4']
    assert jlc[0] == bom_row('R1,R2,R3')
    assert [r['Designator'] for r in read_csv(out / 'rex-bom-hand-assembled.csv')] == ['U1', 'U2']
    assert (out / 'rex-bom-jlc.csv').read_text(encoding='utf-8').splitlines()[0] == \
        '"Comment","Designator","Footprint","LCSC Part #","Qty"'
    assert capsys.readouterr().out.splitlines() == [
        'rex-bom-jlc.csv: 3 lines, 6 parts; hand-assembled: U1, U2', 'no LCSC number: C1']
    (args,) = [line.split('\t') for line in log.read_text(encoding='utf-8').splitlines()]
    assert args[:4] == ['sch', 'export', 'bom', '--exclude-dnp']
    assert args[args.index('--group-by') + 1] == 'Value,Footprint,LCSC'
    assert os.path.realpath(args[-1]) == str(MINIMAL / 'rex.kicad_sch')


def test_bom_without_kicad_cli_stops(tmp_path, run_tool, monkeypatch):
    monkeypatch.setenv('KICAD_CLI', '')
    monkeypatch.setattr('glob.glob', lambda pattern: [])
    with pytest.raises(SystemExit, match='kicad-cli not found'):
        run_tool('fab/make_bom.py', '--out-dir', tmp_path)


def test_bom_output_dir_is_confined(run_tool, fake_kicad_cli):
    fake_kicad_cli(BOM_FIELDS, [])
    with pytest.raises(SystemExit, match='pathguard: refusing'):
        run_tool('fab/make_bom.py', '--out-dir', '/etc')


def pos(ref, x, y, rot, side='top'):
    return {'Ref': ref, 'Val': '', 'Package': '', 'PosX': str(x), 'PosY': str(y), 'Rot': str(rot), 'Side': side}


@pytest.fixture
def cpl_run(tmp_path, run_tool, fake_kicad_cli):
    """Runs make_cpl.py on the real board with the given kicad-cli position rows and BOM lines."""
    def run(rows, bom):
        log = fake_kicad_cli(POS_FIELDS, rows)
        out = tmp_path / 'fab'
        out.mkdir()
        write_csv(out / 'rex-bom-jlc.csv', BOM_FIELDS, bom)
        run_tool('fab/make_cpl.py', MINIMAL / 'rex.kicad_pcb', '--out-dir', out)
        return log, {r['Designator']: r for r in read_csv(out / 'rex-cpl-jlc.csv')}, \
            (out / 'rex-cpl-corrections.txt').read_text(encoding='utf-8')
    return run


def test_cpl_corrects_rotation_and_origin_to_the_easyeda_footprint(cpl_run, capsys):
    log, cpl, notes = cpl_run(
        [pos('R269', 10, 20, 90),          # 0402: EasyEDA footprint matches ours, kept as is
         pos('D4', 30, 40, 90),            # SOT-23: EasyEDA pin 1 is 180 deg away, origin 0.054 mm off
         pos('J5', 50, 60, 0),             # USB-C: EasyEDA origin 1.536 mm behind ours
         pos('SW1', 70, 80, 0),            # 4 symmetric pads: fits at two rotations, pin 1 unverified
         pos('R186', 1, 2, 0),             # no EasyEDA footprint cached for its LCSC number
         pos('C119', 3, 4, 180, side='bottom'),
         pos('FID1', 0, 0, 0), pos('MH1', 0, 0, 0), pos('TP1', 0, 0, 0), pos('J3', 0, 0, 0),
         pos('U1', 0, 0, 0), pos('U2', 0, 0, 0)],
        [bom_row('R269', lcsc='C25779'), bom_row('D4', lcsc='C32677'), bom_row('J5', lcsc='C165948'),
         bom_row('SW1', lcsc='C318884'), bom_row('R186', lcsc='C0000000'), bom_row('C119', lcsc='C16772')])
    assert list(cpl) == ['R269', 'D4', 'J5', 'SW1', 'R186', 'C119']
    assert cpl['R269'] == {'Designator': 'R269', 'Mid X': '10.0000mm', 'Mid Y': '20.0000mm', 'Layer': 'Top',
                           'Rotation': '90'}
    # the SOT-23 turns 180 deg; its EasyEDA origin (0.054 mm along the footprint x) lies along +y at 90 deg
    d4 = cpl['D4']
    assert (d4['Rotation'], d4['Mid X']) == ('270', '30.0000mm')
    assert float(d4['Mid Y'][:-2]) == pytest.approx(40.054, abs=0.002)
    j5 = cpl['J5']
    assert (j5['Rotation'], j5['Mid X']) == ('0', '50.0000mm')
    assert float(j5['Mid Y'][:-2]) == pytest.approx(60 + 1.536, abs=0.002)
    assert cpl['C119'] == {'Designator': 'C119', 'Mid X': '3.0000mm', 'Mid Y': '4.0000mm', 'Layer': 'Bottom',
                           'Rotation': '180'}
    lines = notes.splitlines()
    assert lines[0].startswith('CPL corrections, KiCad footprint -> JLC (EasyEDA) footprint.')
    corrected = lines[1:lines.index('')]
    assert [line.split()[-1] for line in corrected] == ['J5', 'D4']
    assert 'Package_TO_SOT_SMD:SOT-23  C32677  rot +180' in corrected[1]
    review = lines[lines.index('Check in the JLC preview:') + 1:]
    assert review[0].startswith('  SW1: C318884 on Button_Switch_SMD:SW_Push_1P1T_XKB_TS-1187A fits equally')
    assert review[1].startswith('  R186: no EasyEDA footprint for "C0000000" (Resistor_SMD:R_0402_1005Metric)')
    assert review[2] == '  C119: bottom side, not corrected'
    out = capsys.readouterr().out
    assert out.startswith("rex-cpl-jlc.csv: 6 parts {'Top': 5, 'Bottom': 1}; 2 corrected (2 footprint/part pairs")
    assert 'WARNING: bottom-side parts in the CPL' in out
    (args,) = [line.split('\t') for line in log.read_text(encoding='utf-8').splitlines()]
    assert args[:3] == ['pcb', 'export', 'pos']
    assert '--exclude-dnp' in args
    assert args[-1] == str(MINIMAL / 'rex.kicad_pcb')


def test_cpl_leaves_parts_whose_pads_do_not_fit_uncorrected(cpl_run):
    # C13585 is a 1206 capacitor footprint; R269 is an 0402 resistor: the pads do not fit
    _, cpl, notes = cpl_run([pos('R269', 5, 6, 0)], [bom_row('R269', lcsc='C13585')])
    assert cpl['R269']['Mid X'] == '5.0000mm'
    assert cpl['R269']['Rotation'] == '0'
    assert '  R269: C13585 pads do not fit Resistor_SMD:R_0402_1005Metric' in notes


def test_cpl_board_is_confined(run_tool, fake_kicad_cli):
    fake_kicad_cli(POS_FIELDS, [])
    with pytest.raises(SystemExit, match='pathguard: refusing'):
        run_tool('fab/make_cpl.py', '/etc/hostname')
