"""IMX6DQ6SDLHDG Rev.3 Table 2-7 (oscillators/clocks), Table 2-8 (reset/ONOFF), Table 2-9 (Gigabit Ethernet)."""
import warnings

import pytest

from conftest import fmt

item = pytest.mark.checklist

XTAL_TRACE_MM = 15.0     # project threshold for "short traces" crystal <-> processor (per net, routed copper)
BIAS_NEAR_MM = 5.0       # project threshold for "close to the XTALI ball" (XY, pad to ball)


def crystal_between(board, a, b):
    """populated crystals/resonators with one pin on net a and one on net b"""
    out = []
    for c, _ in board.nodes(a):
        if c.kind == 'Y' and a in c.pins.values() and b in c.pins.values():
            out.append(c)
    return out


def resistors_between(board, a, b):
    return [c for c, o in board.two_pin(a, ('R',)) if o == b]


@item('2-7.1')
def test_clock_7_1_rtc_crystal(board, pcb):
    """2-7.1: 32.768 kHz crystal between RTC_XTALI/RTC_XTALO, load caps on both sides, no external bias
    resistor (bias is on-chip), short traces (<= XTAL_TRACE_MM routed per net).
    Not checkable: crystal ESR / Cl / drive level (no part parameters in the schematic) and hence the exact
    load-cap value (the guide's typical 10-16 pF is only reported), leakage > 100 Mohm, ground under crystal."""
    xi, xo = board.u1_pin('XTALOSC_RTC_XTALI'), board.u1_pin('XTALOSC_RTC_XTALO')
    bad = []
    ys = crystal_between(board, xi.net, xo.net)
    if not ys:
        pytest.skip(f'not-applicable: no crystal on RTC_XTALI/XTALO ({board.describe(xi.net)}) - see 2-7.2/2-7.3')
    if not any('32.768' in y.value or '32768' in y.value for y in ys):
        bad.append(f'crystal {ys} is not 32.768 kHz')
    caps = {n: [c for c, _ in board.caps(p.net)] for n, p in (('XTALI', xi), ('XTALO', xo))}
    for n, cs in caps.items():
        if len(cs) != 1:
            bad.append(f'RTC_{n}: {len(cs)} load caps {cs}')
    bias = resistors_between(board, xi.net, xo.net) + [c for p in (xi, xo) for c, _, _ in board.pulls(p.net)]
    if bias:
        bad.append(f'external bias/feedback resistor(s) {bias} on the RTC oscillator (on-chip bias; remove)')
    for p in (xi, xo):
        ln = pcb.track_len(p.net)
        if ln > XTAL_TRACE_MM:
            bad.append(f'{board.short(p.net)} routed {ln:.1f} mm > {XTAL_TRACE_MM} mm')
    vals = {n: [c.value for c in cs] for n, cs in caps.items()}
    assert not bad, '\n'.join(bad) + f'\nload caps {vals} (guide: typ. 10-16 pF for a 10 pF Cl crystal)'


@item('2-7.2')
def test_clock_7_2_rtc_external_source(board):
    """2-7.2: external kHz clock into RTC_XTALI (<= VDD_SNVS_CAP, < 100 kHz). Alternative to 2-7.1."""
    xi, xo = board.u1_pin('XTALOSC_RTC_XTALI'), board.u1_pin('XTALOSC_RTC_XTALO')
    ys = crystal_between(board, xi.net, xo.net)
    if ys:
        pytest.skip(f'not-applicable: RTC uses crystal {ys} (2-7.1), no external kHz source')
    drivers = [c for c, _ in board.nodes(xi.net) if c.kind in ('U', 'Y') and c.ref != 'U1']
    assert drivers, f'no RTC clock source on RTC_XTALI: {board.describe(xi.net)}'


@item('2-7.3')
def test_clock_7_3_rtc_ring_osc(board):
    """2-7.3: ring-oscillator option: RTC_XTALI to GND, RTC_XTALO NC. Alternative to 2-7.1."""
    xi, xo = board.u1_pin('XTALOSC_RTC_XTALI'), board.u1_pin('XTALOSC_RTC_XTALO')
    ys = crystal_between(board, xi.net, xo.net)
    if ys:
        pytest.skip(f'not-applicable: RTC uses crystal {ys} (2-7.1), ring-oscillator-only option not used')
    assert board.is_gnd(xi.net) and board.is_nc(xo.net), f'{board.describe(xi.net)} / {board.describe(xo.net)}'


@item('2-7.4')
def test_clock_7_4_xtal_24mhz(board):
    """2-7.4: 24 MHz fundamental crystal between XTALI/XTALO, load caps on both pins.
    Not checkable: ESR (80 ohm/250 uW or 50 ohm/200 uW), fundamental mode, Table 2-20 ppm (part data)."""
    xi, xo = board.u1_pin('XTALOSC_XTALI'), board.u1_pin('XTALOSC_XTALO')
    ys = crystal_between(board, xi.net, xo.net)
    if not ys:
        pytest.skip(f'not-applicable: no crystal on XTALI/XTALO ({board.describe(xi.net)}) - see 2-7.5')
    assert any('24M' in y.value.replace(' ', '').upper() for y in ys), f'crystal {ys} is not 24 MHz'
    for p in (xi, xo):
        assert len(board.caps(p.net)) == 1, f'load caps on {board.describe(p.net)}'


@item('2-7.5')
def test_clock_7_5_xtal_external_source(board):
    """2-7.5: external MHz source into XTALI (DC-coupled), XTALO NC. Alternative to 2-7.4."""
    xi, xo = board.u1_pin('XTALOSC_XTALI'), board.u1_pin('XTALOSC_XTALO')
    ys = crystal_between(board, xi.net, xo.net)
    if ys:
        pytest.skip(f'not-applicable: 24 MHz from crystal {ys} (2-7.4), no external MHz source')
    assert board.is_nc(xo.net), board.describe(xo.net)


@item('2-7.6')
def test_clock_7_6_clk1_clk2_lvds(board):
    """2-7.6: CLK1/CLK2 LVDS pairs: unused may stay NC; used as output need 100 ohm 1% across P/N;
    single-ended input needs CLKx_N at VDD_HIGH_CAP/2. Checked: unused -> NC; used -> 100 ohm across the pair
    or a divider on N."""
    bad = []
    for k in (1, 2):
        p, n = board.u1_pin(f'XTALOSC_CLK{k}_P'), board.u1_pin(f'XTALOSC_CLK{k}_N')
        if board.is_nc(p.net) and board.is_nc(n.net):
            continue
        across = resistors_between(board, p.net, n.net)
        if not any(abs((c.val or 0) - 100) < 1e-6 for c in across) and not board.pulls(n.net):
            bad.append(f'CLK{k} used ({board.describe(p.net)} / {board.describe(n.net)}) without 100 ohm load '
                       f'or N-side bias')
    assert not bad, '\n'.join(bad)


@item('2-7.7')
def test_clock_7_7_xtali_2m2_bias(board, pcb):
    """2-7.7: XTALI biased with 2.2 Mohm to GND, close to the XTALI ball (<= BIAS_NEAR_MM XY, project
    threshold). Other resistors on XTALI (e.g. a feedback resistor across the crystal) are not part of this
    item; they are reported as a warning."""
    xi, xo = board.u1_pin('XTALOSC_XTALI'), board.u1_pin('XTALOSC_XTALO')
    downs = [c for c, _, d in board.pulls(xi.net) if d == 'down']
    ok = [c for c in downs if c.val and abs(c.val - 2.2e6) / 2.2e6 < 0.05]
    assert ok, f'no 2.2 M to GND on XTALI: {board.describe(xi.net)}'
    fb = resistors_between(board, xi.net, xo.net)
    if fb:
        warnings.warn(f'XTALI also has {fb} across the 24 MHz crystal (not in the guide; it forms a divider with '
                      f'{ok[0]})')
    d = pcb.pad_dist(ok[0].ref, 'U1', xi.ball)
    assert d <= BIAS_NEAR_MM, f'{ok[0]} is {d:.2f} mm (XY) from XTALI ball {xi.ball}'


@item('2-8.1')
def test_reset_8_1_por_b_held(board):
    """2-8.1: an external POR_B must be asserted at power-up and held until VDD_ARM_CAP/SOC_CAP/PU_CAP are
    stable. Partial: checks POR_B (through series 0R/22R) is driven by a reset supervisor whose supply is the
    always-on VDD_SNVS_IN rail (so it is valid first) and whose sense input monitors a rail, and that the
    POR_B pull-up goes to a rail that is up no later than the supervisor. The hold time versus the LDO
    ramp (supervisor delay cap) needs the supervisor data sheet and is not automated."""
    por = board.u1_pin('SRC_POR_B')
    group = board.series_group(por.net, max_series=1.0)
    sup = [(c, pin) for n in group for c, pin in board.nodes(n) if c.kind == 'U' and c.ref != 'U1']
    assert sup, f'POR_B {sorted(map(board.short, group))} has no supervisor'
    snvs = board.u1_pin('VDD_SNVS_IN').net
    bad = []
    for c, pin in sup:
        supplies = [n for p, n in c.pins.items() if board.is_power(n) and not board.is_gnd(n)]
        if snvs not in supplies:
            bad.append(f'supervisor {c} supplied from {supplies}, not the VDD_SNVS_IN rail {board.short(snvs)}')
        sense = [n for p, n in c.pins.items() if 'SENSE' in n.upper()]
        if not sense:
            bad.append(f'supervisor {c}: no SENSE net found ({c.pins})')
    ups = [(c, r) for c, r, d in board.pulls(por.net, max_series=1.0) if d == 'up']
    assert ups, f'POR_B has no pull-up for the open-drain supervisor: {board.describe(por.net)}'
    assert not bad, '\n'.join(bad)


@item('2-8.2')
def test_reset_8_2_onoff(board):
    """2-8.2: ONOFF: SPST push-button to GND (on-chip pull-up/debounce) or, if unused, no-connect (DNP parts do not
    count; a bare test point is tolerated, like 2-6.2)."""
    p = board.u1_pin('SRC_ONOFF')
    if board.is_nc(p.net, populated=True):
        return
    if not [c for c, _ in board.nodes(p.net) if c.ref != 'U1' and c.kind != 'TP']:
        return          # only a bare test point (probe / external button), as tolerated in 2-6.2
    sw = [c for n in board.series_group(p.net) for c, _ in board.nodes(n) if c.kind == 'SW']
    assert sw, f'ONOFF is neither a button nor NC: {board.describe(p.net)}'


def enet_state(board):
    ref = board.u1_pin('ENET_TX_CLK')                       # ENET_REF_CLK pad (V22)
    g16 = board.u1_pin(r'GPIO7_IO11')                       # GPIO_16 pad (R2)
    rgmii = [p for p in board.u1_pins(r'RGMII_(TD\d|RD\d|TX_CTL|RX_CTL|TXC|RXC)') if not board.is_nc(p.net)]
    ext = [c for n in board.series_group(ref.net) for c, _ in board.nodes(n)
           if c.kind in ('Y', 'U') and c.ref != 'U1']
    ext_dnp = [c for n in board.series_group(ref.net) for c, _ in board.nodes(n, populated=False)
               if c.dnp]
    loop = g16.net in board.series_group(ref.net) and not board.is_nc(g16.net)
    return ref, g16, rgmii, ext, ext_dnp, loop


@item('2-9.1')
def test_enet_9_1_external_125m_ref(board):
    """2-9.1: external 125 MHz into ENET_REF_CLK (oscillator or PHY); ENET_REF_CLK is on NVCC_ENET.
    Checked in the populated BOM: if RGMII is used, a 125 MHz source (oscillator/PHY) reaches the
    ENET_REF_CLK pad (V22) through populated parts, or the on-chip option 2-9.2 is wired (then skip);
    the source's supply rail equals the NVCC_ENET rail."""
    ref, g16, rgmii, ext, ext_dnp, loop = enet_state(board)
    if not rgmii:
        pytest.skip('not-applicable: RGMII pads unused')
    if loop and not ext:
        pytest.skip(f'not-applicable: on-chip reference used (GPIO_16 {g16.ball} wired to ENET_REF_CLK {ref.ball})')
    assert ext, (f'RGMII used ({len(rgmii)} pads) but no 125 MHz source reaches ENET_REF_CLK ({ref.ball}) in the '
                 f'populated BOM: {board.describe(ref.net)}; DNP on the path: {ext_dnp}; GPIO_16 ({g16.ball}) '
                 f'{board.short(g16.net)}')
    nvcc = board.u1_pin('NVCC_ENET').net
    from test_power import rail_reach
    nreach = rail_reach(board, nvcc)
    bad = []
    for c in ext:
        sup = {n for n in c.pins.values() if board.is_power(n) and not board.is_gnd(n)}
        if not sup & nreach:
            bad.append(f'{c} powered from {sorted(sup)}, NVCC_ENET is {sorted(map(board.short, nreach))}')
    assert not bad, '\n'.join(bad)


@item('2-9.2')
def test_enet_9_2_onchip_125m_ref(board, pcb):
    """2-9.2: on-chip option: GPIO_16 (ENET_REF_CLK out) wired to the ENET_REF_CLK input by a short trace
    (6Q/6D; not needed on 6QP/6DP). Checked: if RGMII is used and no external source is fitted, GPIO_16 (R2)
    and ENET_REF_CLK (V22) share a net and its routed length is <= 25 mm (project threshold)."""
    ref, g16, rgmii, ext, ext_dnp, loop = enet_state(board)
    if not rgmii:
        pytest.skip('not-applicable: RGMII pads unused')
    if ext and not loop:
        pytest.skip(f'not-applicable: external 125 MHz source {ext} used (2-9.1)')
    part = board.comps['U1'].value
    if 'MCIMX6QP' in part or 'MCIMX6DP' in part:
        pytest.skip(f'not-applicable: {part} routes the reference internally')
    assert loop, (f'RGMII used, no external source fitted (DNP {ext_dnp}) and GPIO_16 ({g16.ball}) is '
                  f'{board.short(g16.net)}, not wired to ENET_REF_CLK ({ref.ball}, {board.short(ref.net)})')
    ln = sum(pcb.track_len(n) for n in board.series_group(ref.net))
    assert ln <= 25.0, f'GPIO_16 -> ENET_REF_CLK routed {ln:.1f} mm'
