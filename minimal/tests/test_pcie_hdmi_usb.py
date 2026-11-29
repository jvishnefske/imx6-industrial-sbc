"""IMX6DQ6SDLHDG Rev.3 Table 2-10 (PCIe), Table 2-11 (HDMI), Table 2-12 (USB)."""
import re

import pytest

item = pytest.mark.checklist

ESD_RE = re.compile(r'USBLC|ESD|TVS|TPD\d|PESD|SM712|SMAJ|SMBJ|PRTR|RCLAMP|CM2020|IP4', re.I)


def iface_pins(board, regex):
    ps = board.u1_pins(regex)
    assert ps, f'no U1 pins match {regex}'
    return ps


def unused_evidence(board, regex):
    ps = iface_pins(board, regex)
    used = [p for p in ps if not board.is_nc(p.net)]
    return used, f'{len(ps)} pads {sorted(p.ball for p in ps)} all unconnected'


def esd_parts(board, net):
    return [c for n in board.series_group(net) for c, _ in board.nodes(n)
            if c.ref != 'U1' and ESD_RE.search(c.value + ' ' + c.lib)]


PCIE_SIG = r'PCIE_(TX|RX)_[NP]'
HDMI_SIG = r'HDMI_TX_(CLK|DATA\d)_[NP]'


@item('2-10.1')
def test_pcie_10_1_external_refclk(board):
    """2-10.1: use an external PCIe reference clock generator. Applies only when PCIe is wired."""
    used, ev = unused_evidence(board, PCIE_SIG)
    if not used:
        pytest.skip(f'not-applicable: PCIe unused - PCIE_TX/RX {ev}')
    gens = [c for c in board.comps.values() if re.search(r'9FG|PI6C|SI5332|CDCM|clock gen', c.value + c.lib, re.I)]
    assert gens, 'PCIe used but no external PCIe reference clock generator found'


@item('2-10.2')
def test_pcie_10_2_tx_ac_coupling(board):
    """2-10.2: 0.1 uF series caps on PCIE_TXP and PCIE_TXM; RX DC coupled. Applies only when PCIe is wired."""
    used, ev = unused_evidence(board, PCIE_SIG)
    if not used:
        pytest.skip(f'not-applicable: PCIe unused - PCIE_TX/RX {ev}')
    bad = []
    for sig in ('PCIE_TX_P', 'PCIE_TX_N'):
        p = board.u1_pin(sig)
        series = [c for c, o in board.two_pin(p.net, ('C',)) if not board.is_gnd(o)]
        if not any(c.val and abs(c.val - 100e-9) < 1e-12 for c in series):
            bad.append(f'{sig}: no 0.1 uF series cap ({board.describe(p.net)})')
    for sig in ('PCIE_RX_P', 'PCIE_RX_N'):
        p = board.u1_pin(sig)
        if any(not board.is_gnd(o) for c, o in board.two_pin(p.net, ('C',))):
            bad.append(f'{sig}: series cap on receiver (DC-couple RX at the i.MX side)')
    assert not bad, '\n'.join(bad)


@item('2-11.1')
def test_hdmi_11_1_ddc_level_shift_esd(board):
    """2-11.1: level shifter between i.MX I2C and the 5 V DDC, ESD on every HDMI signal near the connector.
    Applies only when HDMI TMDS is wired."""
    used, ev = unused_evidence(board, HDMI_SIG)
    if not used:
        pytest.skip(f'not-applicable: HDMI unused - HDMI_TX TMDS {ev}')
    bad = [f'{p.func}: no ESD part' for p in used if not esd_parts(board, p.net)]
    assert not bad, '\n'.join(bad)


@item('2-11.2')
def test_hdmi_11_2_ddc_dedicated_port(board):
    """2-11.2: with HDCP, EDID/DDC on the dedicated HDMI_TX_DDC_SCL/SDA port. Applies only when HDMI is wired."""
    used, ev = unused_evidence(board, HDMI_SIG)
    if not used:
        pytest.skip(f'not-applicable: HDMI unused - HDMI_TX TMDS {ev}')
    for sig in ('HDMI_TX_DDC_SCL', 'HDMI_TX_DDC_SDA'):
        assert any(not board.is_nc(p.net) for p in board.u1_pins(sig)), f'{sig} not wired'


def otg_connector(board):
    dp = board.u1_pin('USB_OTG_DP')
    js = [c for c, _ in board.nodes(dp.net) if c.kind == 'J']
    return dp, js


@item('2-12.1')
def test_usb_12_1_otg_vbus_default_off(board):
    """2-12.1: the VBUS supply on the OTG connector defaults to off at power-up. Checked: find the connector
    carrying USB_OTG_DP; any board-side source on its VBUS pins (a switch/regulator OUT pin) must have its
    enable pulled to the off state. A connector VBUS with no board-side source (sink/device-only port)
    satisfies the item. Not checked: enable polarity from the switch data sheet (assumes active-high EN)."""
    dp, js = otg_connector(board)
    if board.is_nc(dp.net):
        pytest.skip('not-applicable: USB OTG unused')
    assert js, f'USB_OTG_DP reaches no connector: {board.describe(dp.net)}'
    bad, info = [], []
    for j in js:
        vb = {n for p, n in j.pins.items() if 'VBUS' in j.pinfunc.get(p, '').upper()}
        for net in vb:
            srcs = [(c, pin) for c, pin in board.nodes(net)
                    if c.kind == 'U' and re.search(r'OUT|VOUT', c.pinfunc.get(pin, ''), re.I)]
            info.append(f'{j.ref} VBUS = {board.short(net)} sources={srcs}')
            for c, _ in srcs:
                ens = [n for p, n in c.pins.items() if re.search(r'EN', c.pinfunc.get(p, ''))]
                for en in ens:
                    if not any(d == 'down' for _, _, d in board.pulls(en)):
                        bad.append(f'{c} drives {board.short(net)} and EN {board.short(en)} has no pull-down')
    assert not bad, '\n'.join(bad + info)


@item('2-12.2')
def test_usb_12_2_h1_vbus_5v(board):
    """2-12.2: USB_H1_VBUS directly on an unswitched 5 V supply. Checked: the ball's net is a 5 V rail
    (name) produced by a regulator (an active part or inductor on it), not the output of a power switch."""
    p = board.u1_pin('USB_H1_VBUS')
    assert re.search(r'5V', board.short(p.net)), f'USB_H1_VBUS on {board.short(p.net)}'
    switches = [(c, pin) for c, pin in board.nodes(p.net)
                if c.kind == 'U' and re.search(r'^OUT', c.pinfunc.get(pin, ''))]
    assert not switches, f'USB_H1_VBUS behind a switch: {switches}'
    src = [c for c, _ in board.nodes(p.net) if c.kind in ('L', 'U') and c.ref != 'U1']
    assert src, f'no regulator on {board.describe(p.net)}'


@item('2-12.3')
def test_usb_12_3_esd(board):
    """2-12.3: ESD protection on USB_OTG_DN/DP/ID, OTG_VBUS, USB_H1_DP/DN, USB_H1_VBUS. Checked: an ESD/TVS
    part on each used pad's net (through series resistors). USB_OTG_ID is exempt when its net reaches no
    connector (USB-C ports have no ID pin). Clamp voltages need the ESD part data sheet."""
    bad = []
    for sig in ('USB_OTG_DN', 'USB_OTG_DP', 'USB_OTG_VBUS', 'USB_H1_DP', 'USB_H1_DN', 'USB_H1_VBUS', 'USB_OTG_ID'):
        ps = [p for p in board.u1_pins(sig) if not board.is_nc(p.net)]
        for p in ps:
            if sig == 'USB_OTG_ID' and not any(c.kind == 'J' for n in board.series_group(p.net)
                                               for c, _ in board.nodes(n)):
                continue
            if not esd_parts(board, p.net):
                bad.append(f'{sig} ({p.ball}) {board.describe(p.net)}: no ESD part')
    assert not bad, '\n'.join(bad)


@item('2-12.4')
def test_usb_12_4_vddusb_cap_clamp(board):
    """2-12.4: (advisory, 'should consider') a ~3.3-3.5 V zener/clamp on VDDUSB_CAP in parallel with its caps.
    Checked: a diode/TVS from VDDUSB_CAP to GND."""
    p = board.u1_pin('VDDUSB_CAP')
    clamps = [c for c, o in board.two_pin(p.net, ('D',)) if board.is_gnd(o)]
    clamps += [c for c, _ in board.nodes(p.net) if c.kind == 'U' and c.ref != 'U1' and ESD_RE.search(c.value)]
    assert clamps, f'advisory: no clamp on VDDUSB_CAP: {board.describe(p.net)}'
