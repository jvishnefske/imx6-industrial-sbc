"""IMX6DQ6SDLHDG Rev.3 Table 2-13 (reference resistors), Table 2-14 (misc) and Table 2-21 (unused analog)."""
import pytest

item = pytest.mark.checklist

# Table 2-13: (pad, value ohm, interface signal regex used to decide "interface used")
REXT = {
    '2-13.1': ('HDMI_REF', 1600.0, r'HDMI_TX_(CLK|DATA\d)_[NP]'),
    '2-13.2': ('SATA_REXT', 191.0, r'SATA_PHY_(TX|RX)_[NP]'),
    '2-13.3': ('PCIE_REXT', 200.0, r'PCIE_(TX|RX)_[NP]'),
    '2-13.4': ('CSI_REXT', 6040.0, r'CSI_(CLK0|DATA\d)_[NP]'),
    '2-13.5': ('DSI_REXT', 6040.0, r'DSI_(CLK0|DATA\d)_[NP]'),
}


def check_rext(board, iid):
    """REXT to GND with the Table 2-13 value; NC (or any value to GND) is allowed only when the interface is unused.
    Tolerance (1%) is not recorded in the schematic and is not checked."""
    pad, ohm, sig = REXT[iid]
    p = board.u1_pin(pad)
    used = [q for q in board.u1_pins(sig) if not board.is_nc(q.net)]
    if board.is_nc(p.net):
        assert not used, f'{pad} NC but interface used ({[q.func for q in used]})'
        return
    pulls = board.pulls(p.net)
    if not used:
        # interface unused: NC is allowed, so any value to GND is too (owner B9 2026-11-30: SATA_REXT / HDMI_REF
        # resistors re-valued to the nearest JLC basic part, 200R / 1k5, because the PHYs are unused)
        assert all(d == 'down' for _, _, d in pulls), f'{pad} (unused interface): {board.describe(p.net)}'
        return
    assert [(c.val, d) for c, _, d in pulls] == [(ohm, 'down')], f'{pad} (want {ohm:g} ohm to GND): ' \
                                                                f'{board.describe(p.net)}'


@item('2-13.1')
def test_refres_13_1_hdmi_ref_1k6(board):
    """2-13.1: HDMI_REF 1.6 k 1% to GND (NC allowed if HDMI unused). Tolerance not checked."""
    check_rext(board, '2-13.1')


@item('2-13.2')
def test_refres_13_2_sata_rext_191r(board):
    """2-13.2: SATA_REXT 191 ohm 1% to GND (NC allowed if SATA unused). Tolerance not checked."""
    check_rext(board, '2-13.2')


@item('2-13.3')
def test_refres_13_3_pcie_rext_200r(board):
    """2-13.3: PCIE_REXT 200 ohm 1% to GND (NC allowed if PCIe unused). Tolerance not checked."""
    check_rext(board, '2-13.3')


@item('2-13.4')
def test_refres_13_4_csi_rext_6k04(board):
    """2-13.4: CSI_REXT 6.04 k 1% to GND (NC allowed if MIPI CSI unused). Tolerance not checked."""
    check_rext(board, '2-13.4')


@item('2-13.5')
def test_refres_13_5_dsi_rext_6k04(board):
    """2-13.5: DSI_REXT 6.04 k 1% to GND (NC allowed if MIPI DSI unused). Tolerance not checked."""
    check_rext(board, '2-13.5')


@item('2-14.1')
def test_misc_14_1_test_mode(board):
    """2-14.1: TEST_MODE tied to VSS or left unconnected. A pull-down resistor to GND is accepted as a tie
    to VSS (same direction as the on-chip pull-down); anything else fails."""
    p = board.u1_pin('TCU_TEST_MODE')
    if board.is_nc(p.net) or board.is_gnd(p.net):
        return
    others = [c for c, _ in board.nodes(p.net) if c.ref != 'U1']
    pulls = board.pulls(p.net)
    assert pulls and all(d == 'down' for _, _, d in pulls) and len(others) == len(pulls), board.describe(p.net)


# Table 2-21: module -> (signal regex: leave unconnected, supply regex, supply rule, usage regex)
# supply rule: 'gnd' = must be grounded; 'gnd_or_bsdl' = grounded, or powered for boundary scan (footnote 2)
UNUSED = {
    'CCM': (r'XTALOSC_CLK[12]_[NP]', None, None, r'XTALOSC_CLK[12]_[NP]'),
    'CSI1': (r'CSI_(CLK0|DATA[0-3])_[NP]|CSI_REXT', None, 'mipi', r'CSI_(CLK0|DATA[0-3])_[NP]'),
    'DSI1': (r'DSI_(CLK0|DATA[01])_[NP]|DSI_REXT', None, 'mipi', r'DSI_(CLK0|DATA[01])_[NP]'),
    'HDMI': (r'HDMI_TX_(CLK|DATA[0-2])_[NP]|HDMI_TX_DDC_CEC|HDMI_TX_HPD|HDMI_REF', r'HDMI_VPH?', 'gnd',
             r'HDMI_TX_(CLK|DATA[0-2])_[NP]'),
    'LDB': (r'LVDS[01]_(CLK|DATA[0-3])_[NP]', None, None, r'LVDS[01]_(CLK|DATA[0-3])_[NP]'),
    'MLB': (r'MLB_(CLK|DATA|SIG)_[NP]', None, None, r'MLB_(CLK|DATA|SIG)_[NP]'),
    'PCIe': (r'PCIE_REXT|PCIE_(RX|TX)_[NP]', r'PCIE_VP|PCIE_VPH|PCIE_VPTX', 'gnd_or_bsdl', r'PCIE_(RX|TX)_[NP]'),
    'RGMII': (r'RGMII_(RD[0-3]|RX_CTL|RXC|TD[0-3]|TX_CTL|TXC)', None, None,
              r'RGMII_(RD[0-3]|RX_CTL|RXC|TD[0-3]|TX_CTL|TXC)'),
    'SATA': (r'SATA_REXT|SATA_PHY_(RX|TX)_[NP]', r'SATA_VPH?', 'gnd_or_bsdl', r'SATA_PHY_(RX|TX)_[NP]'),
    'USB': (r'USB_H1_DN|USB_H1_DP|USB_H1_VBUS|USB_OTG_CHD_B|USB_OTG_DN|USB_OTG_DP|USB_OTG_VBUS', None, None,
            r'USB_(H1|OTG)_D[NP]'),
}
REXT_OK = {'CSI_REXT', 'DSI_REXT', 'HDMI_REF', 'PCIE_REXT', 'SATA_REXT'}  # Table 2-13 allows populating them


@item('2-14.2')
@pytest.mark.parametrize('module', sorted(UNUSED))
def test_misc_14_2_unused_analog(board, module):
    """2-14.2 / Table 2-21: unused analog interfaces: signal pads NC (a REXT/REF resistor to GND is tolerated,
    Table 2-13), HDMI_VP/VPH grounded, PCIe/SATA VP supplies grounded unless kept powered for boundary scan
    (footnote 2), NVCC_MIPI powered even with CSI/DSI unused (footnote 1). Skips modules in use."""
    sig, sup, rule, use = UNUSED[module]
    used = [p for p in board.u1_pins(use) if not board.is_nc(p.net)]
    if used:
        pytest.skip(f'not-applicable: {module} in use ({len(used)} pads, e.g. {used[0].func} -> '
                    f'{board.short(used[0].net)})')
    bad = []
    for p in board.u1_pins(sig):
        if board.is_nc(p.net, populated=True):      # a ball wired only to DNP parts is open
            continue
        name = [a for a in board._alts(p.func) if a in REXT_OK]
        if name and [d for _, _, d in board.pulls(p.net)] == ['down'] and len(board.nodes(p.net)) == 2:
            continue
        bad.append(f'{p.func} ({p.ball}) should be NC: {board.describe(p.net)}')
    if sup:
        for p in board.u1_pins(sup):
            if board.is_gnd(p.net):
                continue
            if rule == 'gnd':
                bad.append(f'{p.func} ({p.ball}) should be grounded when {module} is unused: {board.describe(p.net)}')
    if rule == 'mipi':
        p = board.u1_pin('NVCC_MIPI')
        from test_power import is_sourced
        if not is_sourced(board, p.net):
            bad.append(f'NVCC_MIPI must stay powered: {board.describe(p.net)}')
    assert not bad, '\n'.join(bad)


@item('2-14.3')
def test_misc_14_3_vdd_fa_fa_ana_gnd(board):
    """2-14.3: VDD_FA and FA_ANA tied to GND."""
    for sig in ('VDD_FA', 'FA_ANA'):
        p = board.u1_pin(sig)
        assert board.is_gnd(p.net), f'{sig} ({p.ball}) on {board.short(p.net)}'


@item('2-14.4')
def test_misc_14_4_gpanaio_nc(board):
    """2-14.4: GPANAIO must be a no-connect."""
    p = board.u1_pin('GPANAIO')
    assert board.is_nc(p.net), board.describe(p.net)


@item('2-14.5')
def test_misc_14_5_nc_contacts(board, pcb):
    """2-14.5: NC contacts unconnected. Checked: the U1 symbol covers all 624 balls of the footprint, and every
    pad named NC* is unconnected in the netlist and has no copper net on the PCB. The ball list itself is
    taken from the symbol (not re-checked against the data sheet)."""
    assert len(board.u1) == 624, f'U1 symbol has {len(board.u1)} pins, BGA-624 expected'
    fp_pads = {p['num'] for p in pcb.pads('U1')}
    assert {p.ball for p in board.u1} == fp_pads, 'symbol pins != footprint pads'
    ncs = [p for p in board.u1 if p.func.upper().startswith('NC')]
    bad = [f'{p.func} ({p.ball}) on {board.short(p.net)}' for p in ncs if not board.is_nc(p.net)]
    padnet = {p['num']: p['net'] for p in pcb.pads('U1')}
    bad += [f'{p.ball} has PCB net {padnet[p.ball]}' for p in ncs if padnet.get(p.ball) and
            not padnet[p.ball].startswith('unconnected-')]
    assert not bad, '\n'.join(bad)


@item('2-14.6')
def test_misc_14_6_manufacture_mode(board):
    """2-14.6: only i.MX 6Solo/6DualLite support SD/MMC Manufacture Mode (informational)."""
    part = board.comps['U1'].value
    if part.startswith(('MCIMX6Q', 'MCIMX6D')) and not part.startswith(('MCIMX6DL', 'MCIMX6S')):
        pytest.skip(f'not-applicable: U1 is {part} (6Quad/6Dual): Manufacture Mode does not exist; nothing to '
                    f'design for')
    pytest.skip(f'needs-judgement: {part} supports Manufacture Mode; decide whether boot straps allow it')
