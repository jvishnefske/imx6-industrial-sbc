"""IMX6DQ6SDLHDG Rev.3 Table 2-6: Power and decouple recommendations."""
import re

import pytest

from conftest import fmt

item = pytest.mark.checklist

BULK_MIN = 1e-6          # caps >= 1 uF count as bulk, smaller ones as decoupling
NEAR_MM = 50 * 0.0254    # 2-6.3: the cap next to the VDD_xx_CAP pins within 50 mil (guide: the bulk; owner: the small one)
ESR_MAX = 1.0            # a resistor <= 1 ohm in series with a cap (rail -> R -> C -> GND or rail -> C -> R -> GND) is an
                         # ESR resistor: the cap is bulk / decoupling of the rail (EB814 asks for one on VDD_HIGH_CAP)
# Owner decision 2026-11-28 ("place the small 0402 low esr capacitor closest to the regulator and a bulk 0402 or 0603
# in a convenient location"), applied to the on-chip LDO outputs of 2-6.3: the cap nearest the rail's balls (XY, pad
# to ball, U1 is on the bottom) must be a small (< 1 uF) 0402 ceramic; the bulk may sit anywhere on the net but must be
# an 0402 / 0603 part. 50 mil for the small cap where physically possible: the top side over the U1 ball field is
# fully populated by the VDD_xx_IN decoupling, so the measured 2026-11-28 distances are the per-rail limits below
# (a regression guard: a later move may only bring the cap closer).
OWNER_SMALL_NEAR_MM = {'/CPU-POWER/+1V2_VDD_ARM_CAP': 4.50, '+1V1_VDDSOC_CAP': 5.90, '/CPU-POWER/+VDDPU': 6.30}


def rail_reach(board, net):
    """nets reachable from `net` through populated 0R-ish links (R <= 1 ohm) and ferrite beads"""
    seen, todo = {net}, [net]
    while todo:
        n = todo.pop()
        for c, other in board.two_pin(n, ('R', 'FB', 'L')):
            if c.kind == 'R' and (c.val is None or c.val > 1.0):
                continue
            if other not in seen and not board.is_gnd(other):
                seen.add(other)
                todo.append(other)
    return seen


def is_sourced(board, net):
    """a rail with a source: some net in its 0R/FB group has an active (U/Q/J) pin other than U1, or is an
    i.MX6 on-chip LDO output (VDDxx_CAP / NVCC_PLL_OUT)"""
    ldo = {p.net for p in board.u1_pins(r'VDD\w*_CAP(_\d+)?|NVCC_PLL_OUT')}
    for n in rail_reach(board, net):
        if n in ldo:
            return True
        if any(c.kind in ('U', 'Q', 'J') and c.ref != 'U1' for c, _ in board.nodes(n)):
            return True
    return False


def esr_caps(board, net):
    """caps hanging off `net` through a series resistor 0 <= R <= ESR_MAX: rail-R-C-GND or rail-C-R-GND (a 0R fitted on an ESR
    footprint still makes the cap the rail's bulk; its ESR value is judged by high_cap_esr_findings)"""
    out = []
    branch = lambda mid: not board.is_gnd(mid) and len(board.nodes(mid, populated=False)) == 2   # R and C only
    for r, mid in board.two_pin(net, ('R',)):
        if r.val is not None and 0 <= r.val <= ESR_MAX and branch(mid):
            out += [(c, f) for c, f in board.caps(mid)]
    for c, mid in board.two_pin(net, ('C',)):
        if branch(mid) and any(r.val is not None and 0 <= r.val <= ESR_MAX and board.is_gnd(o) for r, o in board.two_pin(mid, ('R',))):
            out.append((c, c.val))
    return out


def ldo_nets(board, regex):
    """{net: [U1 pins]} for U1 pins matching regex"""
    out = {}
    for p in board.u1_pins(regex):
        out.setdefault(p.net, []).append(p)
    return out


def only_imx_loads(board, net):
    """non-cap loads on net whose far side reaches anything but U1 pins and caps -> list of offenders"""
    bad = []
    for c, pin in board.non_cap_loads(net):
        if c.kind in ('R', 'FB', 'L') and len(c.pins) == 2:
            other = [n for p, n in c.pins.items() if p != pin][0]
            far = [x for x, _ in board.non_cap_loads(other) if x.ref != c.ref]
            if not far and any(x.ref == 'U1' for x, _ in board.nodes(other)):
                continue
            bad.append(f'{c} -> {board.short(other)} -> {far or "no i.MX6 pin"}')
        else:
            bad.append(f'{c}.{pin}')
    return bad


def check_ldo_group(board, pcb, groups, bulk_value, allow_loads, near_mm=None):
    """shared body of 2-6.3 / 2-6.4"""
    bad, info = [], []
    for name, regex in groups:
        for net, pins in ldo_nets(board, regex).items():
            outputs = sorted({re.sub(r'_\d+$', '', p.func) for p in pins})
            k = len(outputs)
            caps = board.caps(net) + esr_caps(board, net)
            bulk = [(c, f) for c, f in caps if f and f >= BULK_MIN]
            dec = [(c, f) for c, f in caps if f and f < BULK_MIN]
            tot = sum(f for _, f in bulk)
            info.append(f'{board.short(net)} ({"+".join(outputs)}): bulk {[str(c) for c, _ in bulk]}, '
                        f'{len(dec)} decoupling')
            want = [c for c, f in bulk if abs(f - bulk_value) < 1e-9]
            if len(want) != k or abs(tot - k * bulk_value) > 1e-9:
                bad.append(f'{board.short(net)} ({"+".join(outputs)}): want {k} x {fmt(bulk_value, "F")} bulk, '
                           f'have {[str(c) for c, _ in bulk]} = {fmt(tot, "F")}')
            if not dec:
                bad.append(f'{board.short(net)}: no 0.1/0.22 uF decoupling')
            if near_mm is not None:   # owner rule (2026-11-28), see OWNER_SMALL_NEAR_MM
                for c, _ in bulk:
                    if not re.search(r'_0402_|_0603_', c.footprint):
                        bad.append(f'{board.short(net)}: bulk {c} is {c.footprint}, owner wants 0402 / 0603')
                direct = [(c, f) for c, f in board.caps(net) if f]
                if direct:
                    dist = sorted((pcb.min_dist(c.ref, 'U1', net), c.ref, c, f) for c, f in direct)
                    d, _, c, f = dist[0]
                    lim = max(near_mm, OWNER_SMALL_NEAR_MM.get(net, near_mm))
                    info.append(f'{board.short(net)}: nearest cap {c} {d:.2f} mm (limit {lim:.2f} mm)')
                    if f >= BULK_MIN or '_0402_' not in c.footprint:
                        bad.append(f'{board.short(net)}: nearest cap to the balls is {c} ({c.footprint}, {d:.2f} mm), '
                                   f'owner wants the small 0402 low-ESR cap closest')
                    elif d > lim + 1e-6:
                        bad.append(f'{board.short(net)}: small cap {c.ref} {d:.2f} mm from the balls (limit {lim:.2f} mm)')
            esr = {c.ref for c, _ in esr_caps(board, net)} | {r.ref for r, mid in board.two_pin(net, ('R',))
                                                                  if r.val is not None and 0 <= r.val <= ESR_MAX and any(c.ref in
                                                                  {x.ref for x, _ in esr_caps(board, net)} for c, _ in board.caps(mid))}
            if name in allow_loads:
                loads = [x for x in only_imx_loads(board, net) if x.split('(')[0] not in esr]
                if loads:
                    bad.append(f'{board.short(net)}: non-i.MX6 loads {loads}')
            else:
                loads = [f'{c}.{p}' for c, p in board.non_cap_loads(net) if c.ref not in esr]
                if loads:
                    bad.append(f'{board.short(net)}: loads on LDO output (none allowed): {loads}')
    return bad, info



R256_DEVIATION = ('owner decision 2026-12-01: R256 fitted as 0R; footprint kept for a 0R1 per EB814 if LDO_2P5 instability is observed')

@item('2-6.1')
def test_power_6_1_power_up_sequence(board):
    """2-6.1: follow the data-sheet power-up sequence. Partial: checks VDD_SNVS_IN cannot come up after
    VDD_HIGH_IN (same net, or diode-fed from it) and that POR_B is held by a supervisor/driver. The regulator
    enable chain and timing (sheet [18] POWER SEQUENCING) need a scope/simulation and are not automated."""
    snvs = board.u1_pin('VDD_SNVS_IN').net
    high = {p.net for p in board.u1_pins(r'VDDHIGH_IN(_\d+)?')}
    assert len(high) == 1, high
    high = high.pop()
    diode = [c for c, o in board.two_pin(snvs, ('D',)) if o == high]
    assert snvs == high or diode, f'VDD_SNVS_IN {board.short(snvs)} independent of VDD_HIGH_IN {board.short(high)}'
    por = board.u1_pin('SRC_POR_B')
    drivers = [c for c, _ in board.nodes(por.net) if c.kind == 'U' and c.ref != 'U1']
    assert drivers, f'POR_B has no supervisor: {board.describe(por.net)}'


SNVS_SIGNALS = {  # signal: on-chip termination (Table 2-6 #2)
    'SRC_POR_B': 'up', 'SRC_ONOFF': 'up', 'SRC_BOOT_MODE0': 'down', 'SRC_BOOT_MODE1': 'down',
    'SNVS_TAMPER': 'down', 'CCM_PMIC_STBY_REQ': 'od', 'SNVS_PMIC_ON_REQ': 'od', 'TCU_TEST_MODE': 'down'}
NC_IF_UNUSED = ('SRC_ONOFF', 'SNVS_TAMPER', 'CCM_PMIC_STBY_REQ', 'SNVS_PMIC_ON_REQ')


@item('2-6.2')
def test_power_6_2_snvs_in_not_overloaded(board):
    """2-6.2: do not overload VDD_SNVS_IN. Checked: unused ONOFF / TAMPER / PMIC_STBY_REQ / PMIC_ON_REQ are
    no-connects (a bare test point is tolerated), and no external pull opposes an SNVS-domain on-chip
    pull-down (TAMPER, TEST_MODE, BOOT_MODEx would draw static current from the SNVS supply) unless the pin is
    actively used (switch/FET/IC on the net). Current budget of the SNVS supply is not computed."""
    bad = []
    for sig, onchip in SNVS_SIGNALS.items():
        p = board.u1_pin(sig)
        pulls = board.pulls(p.net)
        straps = {c.ref for c, _, _ in pulls}
        users = [c for c, _ in board.nodes(p.net) if c.ref != 'U1' and c.ref not in straps and c.kind != 'TP']
        if sig in NC_IF_UNUSED and not users and not board.is_nc(p.net):
            extra = [c for c, _ in board.nodes(p.net) if c.ref != 'U1' and c.kind != 'TP']
            if extra:
                bad.append(f'{sig} ({p.ball}) unused but connected: {board.describe(p.net)} -> leave NC')
        if onchip == 'down' and not users:
            ups = [c for c, _, d in pulls if d == 'up']
            if ups:
                bad.append(f'{sig} ({p.ball}): external pull-up {ups} against on-chip pull-down loads SNVS')
    assert not bad, '\n'.join(bad)


@item('2-6.3')
def test_power_6_3_ldo_22uf_bulk(board, pcb):
    """2-6.3: exactly one 22 uF bulk per on-chip LDO output VDD_ARM_CAP / VDDARM23_CAP / VDD_SOC_CAP /
    VDD_PU_CAP (outputs tied on one net need one each), plus 0.1/0.22 uF decoupling; no loads on ARM/ARM23/PU, only
    i.MX6 pins (via 0R/FB) on SOC_CAP. 'Total bulk' counts every cap >= 1 uF on the net (the guide warns larger
    capacitance slows the ramp). Placement: OWNER DECISION 2026-11-28 replaces the guide's "bulk < 50 mil from the
    pins": the cap nearest the balls (XY, pad to ball) is a small 0402 ceramic, within 50 mil where physically
    possible, else within the recorded per-rail limit (OWNER_SMALL_NEAR_MM); the bulk sits anywhere on the net and is
    an 0402 / 0603 part. Not checkable: ESR of the parts."""
    groups = [('ARM', r'VDDARM_CAP_\d+|VDDARM23_CAP_\d+'), ('SOC', r'VDDSOC_CAP_\d+'), ('PU', r'VDDPU_CAP_\d+')]
    bad, info = check_ldo_group(board, pcb, groups, 22e-6, allow_loads=('SOC',), near_mm=NEAR_MM)
    assert not bad, '\n'.join(bad) + '\n-- ' + '\n-- '.join(info)


@item('2-6.4')
def test_power_6_4_ldo_10uf_bulk(board, pcb):
    """2-6.4: exactly one 10 uF bulk on each of VDD_HIGH_CAP, NVCC_PLL_OUT, VDD_USB_CAP plus 0.1/0.22 uF
    decoupling; no loads on NVCC_PLL_OUT / VDDUSB_CAP; VDDHIGH_CAP only i.MX6 loads.
    Not checkable: ESR (see 2-6.10/2-6.14)."""
    groups = [('HIGH', r'VDDHIGH_CAP_\d+'), ('PLL', r'NVCC_PLL_OUT'), ('USB', r'VDDUSB_CAP')]
    bad, info = check_ldo_group(board, pcb, groups, 10e-6, allow_loads=('HIGH',))
    assert not bad, '\n'.join(bad) + '\n-- ' + '\n-- '.join(info)


@item('2-6.5')
def test_power_6_5_snvs_cap_220n(board):
    """2-6.5: one 0.22 uF on VDD_SNVS_CAP, no bulk, no loads."""
    p = board.u1_pin('VDD_SNVS_CAP')
    caps = board.caps(p.net)
    loads = board.non_cap_loads(p.net)
    assert [f for _, f in caps] == [pytest.approx(220e-9)] and not loads, board.describe(p.net)


@item('2-6.6')
def test_power_6_6_vdd_soc_in_66uf(board):
    """2-6.6: VDD_SOC_IN needs 66 uF bulk. Checked: sum of caps >= 1 uF on the VDD_SOC_IN net itself
    (caps behind a ferrite bead / on the upstream rail are reported but not counted)."""
    nets = {p.net for p in board.u1_pins(r'VDDSOC_IN_\d+')}
    assert len(nets) == 1, nets
    net = nets.pop()
    bulk = [(c, f) for c, f in board.caps(net) if f and f >= BULK_MIN]
    tot = sum(f for _, f in bulk)
    up = [(c, o) for c, o in board.two_pin(net, ('FB', 'L', 'R')) if not board.is_gnd(o)]
    upbulk = {board.short(o): fmt(sum(f for _, f in board.caps(o) if f and f >= BULK_MIN), 'F') for _, o in up}
    assert tot >= 66e-6 - 1e-12, (f'{board.short(net)} bulk {[str(c) for c, _ in bulk]} = {fmt(tot, "F")} < 66 uF; '
                                  f'fed via {[str(c) for c, _ in up]} from {upbulk}')


@item('2-6.7')
def test_power_6_7_ripple_5pct(board):
    """2-6.7: ripple < 5% Vp-p on all VDD_xxx_IN / VDD_xxx_CAP. Requires bench measurement."""
    rails = sorted({board.short(p.net) for p in board.u1_pins(r'VDD\w*_(IN|CAP)(_\d+)?')})
    pytest.skip(f'needs-measurement: ripple is a bench (scope) check; rails {rails}')


@item('2-6.8')
def test_power_6_8_nvcc_lvds2p5_powered(board):
    """2-6.8: NVCC_LVDS2P5 powered even when LVDS is unused (DDR/RGMII pre-drivers). Checked: the ball's net
    reaches, via populated 0R/FB links, a rail with a regulator, or VDDHIGH_CAP."""
    p = board.u1_pin('NVCC_LVDS2P5')
    high = board.u1_pins(r'VDDHIGH_CAP_\d+')[0].net
    reach = rail_reach(board, p.net)
    assert high in reach or is_sourced(board, p.net), \
        f'NVCC_LVDS2P5 not powered: {board.describe(p.net)}; reach {sorted(map(board.short, reach))}'


@item('2-6.9')
def test_power_6_9_nvcc_eim_rails(board):
    """2-6.9: NVCC_EIM0/1/2 (K19/L19/M19) are separate rails on 6Q/6D, one rail on 6DL/6S. Checked: all three
    are powered from a sourced rail; reports whether they share one (then the board is also 6DL/6S-safe)."""
    ps = board.u1_pins(r'NVCC_EIM\d')
    assert sorted(p.ball for p in ps) == ['K19', 'L19', 'M19'], [p.ball for p in ps]
    bad = [f'{p.func} ({p.ball}) on {board.short(p.net)} not sourced' for p in ps if not is_sourced(board, p.net)]
    assert not bad, '\n'.join(bad)


def high_cap_esr_findings(board):
    nets = {p.net for p in board.u1_pins(r'VDDHIGH_CAP_\d+')}
    assert len(nets) == 1, nets
    net = nets.pop()
    bad = []
    for c, f in board.caps(net):
        if f and f >= BULK_MIN:
            fp = c.footprint
            ceramic = not re.search(r'CP_|Tantalum|Elec|Polymer', fp)
            if ceramic:
                bad.append(f'bulk {c} ({fp}) sits directly on {board.short(net)} with no series resistor: '
                           f'an MLCC has ESR << 85 mohm')
    # bulk through a series resistor: the resistor must give >= 85 mohm (a fitted 0R does not)
    for r, mid in board.two_pin(net, ('R',)):
        if r.val is not None and r.val < 0.085 and any(f and f >= BULK_MIN for _, f in board.caps(mid)):
            bad.append(f'series ESR resistor {r} = {r.val:g} ohm < 85 mohm')
    for c, mid in board.two_pin(net, ('C',)):
        if c.val and c.val >= BULK_MIN and not board.is_gnd(mid):
            for r, o in board.two_pin(mid, ('R',)):
                if board.is_gnd(o) and r.val is not None and r.val < 0.085:
                    bad.append(f'series ESR resistor {r} = {r.val:g} ohm < 85 mohm (bulk {c})')
    return net, bad


@item('2-6.10')
@pytest.mark.xfail(reason=R256_DEVIATION, strict=False)
def test_power_6_10_vdd_high_ldo_esr(board):
    """2-6.10: 6D/6Q LDO_2P5 (VDD_HIGH_CAP) bulk capacitor needs >= 85 mohm ESR, else a series resistor
    (EB814). Checked: every bulk cap on VDD_HIGH_CAP is either non-ceramic (tantalum/polymer footprint) or
    reaches the net through a series resistor. Part ESR itself is not in the design data."""
    net, bad = high_cap_esr_findings(board)
    assert not bad, '\n'.join(bad)


@item('2-6.11')
def test_power_6_11_snvs_coin_cell_diode(board):
    """2-6.11: coin-cell VDD_SNVS_IN needs a Schottky from VDD_HIGH_IN (cathode at SNVS_IN); or tie
    VDD_SNVS_IN and VDD_HIGH_IN together. Checked: one of the two topologies."""
    snvs = board.u1_pin('VDD_SNVS_IN').net
    high = board.u1_pins(r'VDDHIGH_IN(_\d+)?')[0].net
    if snvs == high:
        return
    ok = False
    for c, pin in board.nodes(snvs):
        if c.kind == 'D' and len(c.pins) == 2:
            other = [n for p, n in c.pins.items() if p != pin][0]
            func = c.pinfunc.get(pin, '')
            if other == high and (pin == '1' or func.startswith('K')):
                ok = True
    assert ok, f'VDD_SNVS_IN {board.describe(snvs)}'


@item('2-6.12')
def test_power_6_12_bsdl_phy_supplies(board):
    """2-6.12: for boundary scan, PCIE_VP/VPH/VPTX and SATA_VP/VPH must be powered. Checked: each is fed from
    a sourced rail through populated 0R/FB. If they are all grounded (Table 2-21 unused-PHY option) the design
    gave up BSDL and the test skips with that evidence."""
    ps = board.u1_pins(r'PCIE_VP|PCIE_VPH|PCIE_VPTX|SATA_VP|SATA_VPH')
    assert len(ps) == 5, [p.func for p in ps]
    grounded = [p for p in ps if board.is_gnd(p.net)]
    if len(grounded) == len(ps):
        pytest.skip('not-applicable: all PHY supplies grounded, boundary scan not supported by design')
    bad = [f'{p.func} ({p.ball}) {board.describe(p.net)}' for p in ps if not is_sourced(board, p.net)]
    assert not bad, '\n'.join(bad)


@item('2-6.13')
def test_power_6_13_pf0100_coin_cell_resistor(board):
    """2-6.13: PF0100 charging a coin cell on VDD_SNVS_IN needs a series current-limit resistor.
    Applies only with a PF0100 PMIC and a coin cell."""
    pmic = [c for c in board.comps.values() if re.search(r'PF0100|PFUZE', c.value + c.lib, re.I)]
    cells = [c for c in board.comps.values() if re.search(r'Battery|BT\d|coin|CR20', c.ref + c.lib + c.value, re.I)]
    if not pmic or not cells:
        regs = sorted(f'{c.ref}={c.value}' for c in board.comps.values()
                      if c.kind == 'U' and re.search(r'ISL|TPS|MIC|AP2|PF', c.value))
        pytest.skip(f'not-applicable: no PF0100 PMIC ({regs}) / no coin cell ({[c.ref for c in cells]}); '
                    f'VDD_SNVS_IN = {board.short(board.u1_pin("VDD_SNVS_IN").net)}')
    snvs = board.u1_pin('VDD_SNVS_IN').net
    assert any(c.kind == 'R' for c, _ in board.nodes(snvs)), board.describe(snvs)


@item('2-6.14')
@pytest.mark.xfail(reason=R256_DEVIATION, strict=False)
def test_power_6_14_vdd_high_cap_esr(board):
    """2-6.14: >= 85 mohm external ESR on VDD_HIGH_CAP (H10, J10) (EB814). Same check as 2-6.10, plus the
    balls must be H10/J10 on one net."""
    balls = sorted(p.ball for p in board.u1_pins(r'VDDHIGH_CAP_\d+'))
    assert balls == ['H10', 'J10'], balls
    net, bad = high_cap_esr_findings(board)
    assert not bad, '\n'.join(bad)
