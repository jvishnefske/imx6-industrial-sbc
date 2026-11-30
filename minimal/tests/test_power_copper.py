"""Power copper: narrowest copper cross-section on every width-ruled power rail (rex.kicad_dru "POWER RULES"),
IPC-2221 temperature rise at the rail's rated current, and the via-limited current.

Board: a temp copy of rex.kicad_pcb + .kicad_pro + .kicad_dru is zone-refilled by
`kicad-cli pcb drc --refill-zones --save-board` (once per session); tools/power_copper_dump.py (KiCad python) dumps
each rail's copper union per layer (tracks, arcs, pads, via rings, FILLED zone polygons incl. strips), its pads and
vias; tools/power_copper.py (numpy/scipy) does the analysis. The KiCad sources are only read.

Model
  * Current path = all copper of the net from the source pads (regulator output / inductor pad / ferrite output /
    connector, per rail in RAILS) to a load cluster (pad set). Every copper layer is rasterised (pitch per rail,
    0.025-0.1 mm, ~1/12 of the rule width); 8-neighbour grid graph with Boykov-Kolmogorov edge weights, so a cut's
    capacity is its Euclidean length (+-5 %, calibrated on strips at 0/22.5/45 deg).
  * Layers in parallel = parallel conductors: vias (and plated holes) are zero-resistance links between the layers
    they have a ring on, and the min cut of the whole 3-D copper graph between source and load is the bottleneck
    cross-section: per layer the cut's width W_L (several necks on one layer are summed). Edge weights are
    current-equivalent per mm (outer 1.0, inner (0.024/0.048)^(1/0.725) * 0.689/1.378 = 0.19), i.e. the cut
    minimises sum(W_L * weight_L); dT is then solved exactly for the parallel set:
        I = sum_L k_L * dT^0.44 * (W_L[mil] * t_L[mil])^0.725,  k 0.048 outer / 0.024 inner, t 1.378 / 0.689 mil
    (summing widths of separate necks on a layer and the linear cut weights are both conservative, A^0.725 is
    concave). "neck" below = the cut widths; "eq" = outer-equivalent width sum(W_L * weight_L).
  * Neck-down exemption (as the DRC rule's courtyard exemption): copper within 1 mm of a source/load pad that lies in
    its footprint courtyard is free (infinite capacity), so BGA/QFN/passive pad necks do not count; also copper within
    0.5 mm of a via ring (current spreading at the barrel; vias are assessed by the via max-flow below).
  * Via-limited current = port of kopt-rs B3 viaflow.py (DESIGN-AUTOROUTER.md section 20): per-layer connected copper
    components, each via / plated hole a node of IPC external ampacity at dT 10 C (plating 0.025 mm), max flow from
    the source pads' components to the load's. 'same layer' = a source and a load share one component (no layer
    change needed); reported, not asserted.
Assertion: dT at rated current (the max rated current in the dru header, the rule basis) <= 10 C at the worst
cluster of the rail. realistic_A (default = rated) is printed alongside for the owner to fill in.
"""
import concurrent.futures
import json
import math
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from conftest import BOARD_DIR, NICE, _pcbnew_python

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'tools'))
import power_copper as pc  # noqa: E402

DT_MAX = 10.0
WORKERS = 6

# ----------------------------------------------------------------------------------------------- rails
# rated_A: rex.kicad_dru POWER RULES header (max rated current of the source / series element).
# realistic_A: expected load current; default = rated, owner may fill in.
# src / clusters: pad specs 'REF' (all pads of REF on the net), 'REF.PAD', '=VALUE' (every footprint of that value).
P33, P1375, P25, P15 = '/PWR 3V3, 1V375/', '/PWR 3V3, 1V375/', '/PWR 2V5, 1V5-SchDoc/', '/PWR 2V5, 1V5-SchDoc/'
RAILS = {
    '+VIN': dict(net='+VIN', rated_A=5.0, src=['J4'],
                 clusters={'converters (Q3/Q4/Q6/Q7 drains, U11/U12/U13/U16)':
                           ['Q3.8', 'Q4.8', 'Q6.8', 'Q7.8', 'U11', 'U12', 'U13', 'U16'],
                           # branches (a union sink hides a narrow branch): worst-case input current per converter,
                           # P_out / 0.85 / 11.4 V (dru header): U11 16.5 + 7.98 W, U13 12.5 + 7.5 W, U16 10 W
                           'U11 branch (Q3/Q4 drains, 2.6 A)': ['Q3.8', 'Q4.8', 'U11'],
                           'U13 branch (Q6/Q7 drains, 2.1 A)': ['Q6.8', 'Q7.8', 'U13'],
                           'U16 branch (+5V buck, 1.1 A)': ['U16']},
                 cluster_A={'U11 branch (Q3/Q4 drains, 2.6 A)': 2.6, 'U13 branch (Q6/Q7 drains, 2.1 A)': 2.1,
                            'U16 branch (+5V buck, 1.1 A)': 1.1}),
    '+3V3': dict(net='+3V3', rated_A=5.0, src=['L1.1'], clusters={'U1 + 0R branches': ['U1', '=0R'],
                                                                 'ETH branch (FB7 2 A, U9)': ['FB7', 'U9']},
                 cluster_A={'ETH branch (FB7 2 A, U9)': 2.0}),
    '+1V375': dict(net='+1V375', rated_A=5.8, src=['L2.2'],
                   clusters={'U1 VDDARM': ['U1'], 'FB2 (VDDSOC_IN, 2.5 A)': ['FB2']}, cluster_A={'FB2 (VDDSOC_IN, 2.5 A)': 2.5}),
    '+2V5': dict(net='+2V5', rated_A=5.0, src=['L4.1'], clusters={'0R branches + FB6 + Y4': ['=0R', 'FB6', 'Y4']}),
    '+1V5_DDR': dict(net='+1V5_DDR', rated_A=5.0, src=['L5.2'], clusters={'U1 + U2': ['U1', 'U2']}),
    'PHASE1_3V3': dict(net=P33 + 'PHASE1_3V3', rated_A=5.0, src=['Q3.5', 'Q3.6', 'Q3.7'], clusters={'L1': ['L1.2']}),
    'PHASE2_1V375': dict(net=P1375 + 'PHASE2_1V375', rated_A=5.8, src=['Q4.5', 'Q4.6', 'Q4.7'], clusters={'L2': ['L2.1']}),
    'PHASE1_2V5': dict(net=P25 + 'PHASE1_2V5', rated_A=5.0, src=['Q6.5', 'Q6.6', 'Q6.7'], clusters={'L4': ['L4.2']}),
    'PHASE2_1V5': dict(net=P15 + 'PHASE2_1V5', rated_A=5.0, src=['Q7.5', 'Q7.6', 'Q7.7'], clusters={'L5': ['L5.1']}),
    '+5V_USB_VBUS': dict(net='+5V_USB_VBUS', rated_A=2.0, src=['L6.2'], clusters={'U17 + U1 + ESD': ['U17', 'U1', 'U15', 'U18']}),
    'BUCK5_SW': dict(net='/IO/BUCK5_SW', rated_A=2.0, src=['U16.2'], clusters={'L6': ['L6.1']}),
    'USB_HOST_VBUS': dict(net='/IO/USB_HOST_VBUS', rated_A=1.0, src=['U17.1'], clusters={'J5': ['J5']}),
    '+1V375_VDDSOC_IN': dict(net='/CPU-POWER/+1V375_VDDSOC_IN', rated_A=2.5, src=['FB2.2'], clusters={'U1': ['U1']}),
    '+2V5_ETH_DVDDH': dict(net='+2V5_ETH_DVDDH', rated_A=2.0, src=['FB6.2'], clusters={'U8': ['U8']}),
    '+3V3_ETH_AVDDH': dict(net='+3V3_ETH_AVDDH', rated_A=2.0, src=['FB7.2'], clusters={'U8': ['U8']}),
    '+1V2_ETH': dict(net='+1V2_ETH', rated_A=0.6, src=['U9'], clusters={'FB3 + FB4': ['FB3', 'FB4']}),
    '+1V2_ETH_AVDDL': dict(net='+1V2_ETH_AVDDL', rated_A=0.6, src=['FB4.2'], clusters={'U8': ['U8']}),
    '+1V2_ETH_DVDDL': dict(net='+1V2_ETH_DVDDL', rated_A=0.6, src=['FB3.2'], clusters={'U8': ['U8']}),
    'SW_EP': dict(net='/ETHERNET_PHY/SW_EP', rated_A=0.6, src=['U9.3', 'U9.4', 'U9.5', 'U9.6'], clusters={'U9 EP': ['U9.14']}),
    '+3V0_ALWAYS': dict(net='+3V0_ALWAYS', rated_A=0.5, src=['L3.2'], clusters={'U1 + U6': ['U1', 'U6']}),
    'SW_3V0_SNVS': dict(net=P33 + 'SW_3V0_SNVS', rated_A=0.5, src=['U12.9'], clusters={'L3': ['L3.1']}),
    '+5V_LDO1': dict(net='+5V_LDO1', rated_A=0.1, src=['U11.7'], clusters={'R116 (-> PVCC1)': ['R116']}),
    '+5V_LDO2': dict(net='+5V_LDO2', rated_A=0.1, src=['U13.7'], clusters={'R140 (-> PVCC2)': ['R140']}),
    '+5V_PVCC1': dict(net='+5V_PVCC1', rated_A=0.1, src=['R116'], clusters={'U11 + R118': ['U11', 'R118']}),
    '+5V_PVCC2': dict(net='+5V_PVCC2', rated_A=0.1, src=['R140'], clusters={'U13 + R142': ['U13', 'R142']}),
    '+5V_VCC1': dict(net='+5V_VCC1', rated_A=0.1, src=['R118'], clusters={'U11': ['U11']}),
    '+5V_VCC2': dict(net='+5V_VCC2', rated_A=0.1, src=['R142'], clusters={'U13': ['U13']}),
}
for _r in RAILS.values():
    _r.setdefault('realistic_A', _r['rated_A'])
    # raster pitch ~ 1/12 of the outer rule width (IPC-2221 at 10 C), 0.025 .. 0.1 mm
    _w = (_r['rated_A'] / (pc.K_OUTER * DT_MAX ** 0.44)) ** (1 / 0.725) / pc.OUTER_T_MIL * pc.MIL
    _r['pitch'] = min(0.1, max(0.025, _w / 12))


# ----------------------------------------------------------------------------------------------- fixtures
@pytest.fixture(scope='session')
def power_dump(kicad_cli, kicad_out):
    """zone-refilled temp copy of the board -> power_copper_dump.py JSON"""
    d = kicad_out / 'power_copper'
    d.mkdir(exist_ok=True)
    for f in ('rex.kicad_pcb', 'rex.kicad_pro', 'rex.kicad_dru'):
        shutil.copy(BOARD_DIR / f, d / f)
    r = subprocess.run(NICE + [kicad_cli, 'pcb', 'drc', '--refill-zones', '--save-board', '-o', str(d / 'drc.rpt'),
                               str(d / 'rex.kicad_pcb')], capture_output=True, text=True, timeout=900)
    if not (d / 'drc.rpt').exists():
        pytest.fail(f'kicad-cli drc --refill-zones failed: {r.stderr[-1500:]}')
    py, pypath = _pcbnew_python(kicad_cli)
    if not py:
        pytest.skip('pcbnew python not found (set KICAD_PYTHON / KICAD_PYTHONPATH)')
    (d / 'nets.json').write_text(json.dumps([r['net'] for r in RAILS.values()]))
    out = d / 'copper.json'
    r = subprocess.run(NICE + [py, str(HERE / 'tools' / 'power_copper_dump.py'), str(d / 'rex.kicad_pcb'),
                               str(d / 'nets.json'), str(out)], capture_output=True, text=True,
                       env=dict(os.environ, PYTHONPATH=pypath), timeout=900)
    if r.returncode != 0 or not out.exists():
        pytest.fail(f'power copper dump failed: {r.stderr[-1500:]}')
    return out


class Results(dict):
    """rail -> (worst cluster row, all rows); short repr for pytest's failure report"""

    def __repr__(self):
        return f'<power copper results: {len(self)} rails>'


def _rail_row(name, rail, res):
    """worst cluster of a rail -> summary row"""
    rows = []
    for cname, r in res.items():
        I = rail.get('cluster_A', {}).get(cname, rail['rated_A'])
        Ireal = min(I, rail['realistic_A'])
        if r.get('same'):
            dT, dTr = 0.0, 0.0
        else:
            par = [(w, r['outer'][L]) for L, w in r['widths'].items()]
            dT, dTr = pc.ipc_dT(I, par), pc.ipc_dT(Ireal, par)
        rows.append(dict(rail=name, cluster=cname, I=I, I_real=Ireal, dT=dT, dT_real=dTr, **r))
    return max(rows, key=lambda x: x['dT']), rows


@pytest.fixture(scope='session')
def power_results(power_dump, request):
    with concurrent.futures.ProcessPoolExecutor(WORKERS) as ex:
        futs = {n: ex.submit(pc.analyse_rail, str(power_dump), r) for n, r in RAILS.items()}
        res = {n: f.result() for n, f in futs.items()}
    out = Results((n, _rail_row(n, RAILS[n], res[n])) for n in RAILS)
    table = summary_table(out)
    (power_dump.parent / 'summary.txt').write_text(table + '\n')
    print('\n' + table)
    tr = request.config.pluginmanager.get_plugin('terminalreporter')
    if tr is not None:
        request.addfinalizer(lambda: tr.write_line('\n' + table))
    return out


# ----------------------------------------------------------------------------------------------- report
def neck_str(r, n=4):
    if r.get('same'):
        return 'exempt (source and load within the pad neck-down zone)'
    if not r['widths']:
        return 'NO COPPER PATH'
    ps = r['pieces']
    return ' + '.join(f'{w:.2f} {L} @({x:.1f},{y:.1f})' for L, w, x, y in ps[:n]) + (
        f' + {len(ps) - n} more' if len(ps) > n else '')


def via_str(r):
    if r['via_A'] is None:
        return 'same layer'
    return f'{r["via_A"]:.2f} A' + ('*' if r['via_same'] else '')


def summary_table(out):
    lines = ['POWER COPPER (worst cluster per rail; dT IPC-2221 at the neck; via A = via max-flow at dT 10 C, '
             '* = some loads same-layer as the source; neck = min-cut pieces, mm layer @(x,y))',
             f'{"rail":<17} {"rated":>5} {"real":>5} {"eq mm":>6} {"dT rated":>9} {"dT real":>8} {"via A":>10}  '
             f'{"":4} neck (per layer, location)  [cluster]']
    for n, (w, _) in out.items():
        eq = 'inf' if w.get('same') else f'{w["eq_outer_mm"]:.2f}'
        lines.append(f'{n:<17} {w["I"]:>5.1f} {w["I_real"]:>5.1f} {eq:>6} {_f(w["dT"]):>9} {_f(w["dT_real"]):>8} '
                     f'{via_str(w):>10}  {"ok" if w["dT"] <= DT_MAX else "FAIL":4} {neck_str(w)}  [{w["cluster"]}]')
    return '\n'.join(lines)


def _f(x):
    return 'inf' if math.isinf(x) else (f'{x:.1f}' if x < 1e4 else f'{x:.1e}')


# ----------------------------------------------------------------------------------------------- tests
@pytest.mark.parametrize('rail', list(RAILS))
def test_power_copper_dT(power_results, rail):
    worst, rows = power_results[rail]
    msg = [f'{rail} ({RAILS[rail]["net"]}), source {RAILS[rail]["src"]}:']
    for r in rows:
        msg.append(f'  -> {r["cluster"]} ({r["n_dst"]} pads): I {r["I"]:.1f} A, neck {neck_str(r)}, '
                   f'eq outer {r["eq_outer_mm"]:.2f} mm, dT {_f(r["dT"])} C (realistic {r["I_real"]:.1f} A: '
                   f'{_f(r["dT_real"])} C), via-limited {via_str(r)}'
                   + (f', via cut {r["via_cut"][:6]}' if r['via_A'] is not None and r['via_A'] < r['I'] else '')
                   + (f', same-layer loads {r["via_same"][:6]}' if r['via_same'] else ''))
    assert worst['n_src'] and worst['n_dst'], '\n'.join(msg + ['  source or load pads not found'])
    assert worst['dT'] <= DT_MAX, '\n'.join(msg + [f'  dT {_f(worst["dT"])} C > {DT_MAX} C at rated current'])
