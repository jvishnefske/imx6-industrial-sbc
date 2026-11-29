"""IMX6DQ6SDLHDG Rev.3 Table 2-2 (EIM boot) and Table 2-3 (BOOT_MODE inputs)."""
import re

import pytest

item = pytest.mark.checklist


def boot_cfg_pins(board):
    out = []
    for p in board.u1_pins(r'SRC_BOOT_CFG\d\d'):
        bit = int([a for a in board._alts(p.func) if a.startswith('SRC_BOOT_CFG')][0][12:])
        out.append((bit, p))
    return sorted(out, key=lambda x: x[0])


def strap_level(board, net):
    """('0'|'1'|'X'|'NC', reason) from the populated pull resistors on a boot net"""
    if board.is_nc(net):
        return 'NC', 'unconnected'
    pulls = board.pulls(net)
    up = [c for c, _, d in pulls if d == 'up']
    dn = [c for c, _, d in pulls if d == 'down']
    if up and not dn:
        return '1', f'up {up}'
    if dn and not up:
        return '0', f'down {dn}'
    if not up and not dn:
        return 'NC', f'no populated strap ({board.describe(net)})'
    g = lambda cs: 1.0 / sum(1.0 / max(c.val or 0.0, 1e-3) for c in cs)  # parallel resistance
    ru, rd = g(up), g(dn)
    v = rd / (ru + rd)
    if v >= 0.8:
        return '1', f'divider {up}/{dn} = {v:.2f} VDD'
    if v <= 0.2:
        return '0', f'divider {up}/{dn} = {v:.2f} VDD'
    return 'X', f'mid-rail divider {up}/{dn} = {v:.2f} VDD'


def functional_loads(board, net):
    """components on a boot net other than U1 and the strap resistors to rails"""
    straps = {c.ref for c, _, _ in board.pulls(net)}
    return [(c, p) for c, p in board.nodes(net) if c.ref != 'U1' and c.ref not in straps]


@item('2-2.1')
def test_eim_2_1_boot_resistor_network(board):
    """2-2.1: EIM boot pins that are used after boot get a passive resistor network (14.7 k / 4.7 k) with
    series isolation, never a hard tie. Checked: any BOOT_CFG net with a functional load besides its straps
    must be strapped only through resistors >= 1 k. Nets that carry nothing but straps may be hard-tied (0R)."""
    bad = []
    for bit, p in boot_cfg_pins(board):
        loads = functional_loads(board, p.net)
        if not loads:
            continue
        hard = [c for c, _, _ in board.pulls(p.net) if (c.val or 0) < 1e3]
        if hard:
            bad.append(f'BOOT_CFG{bit:02d} ({p.ball}) used by {loads} but hard-strapped by {hard}')
    assert not bad, '\n'.join(bad)


@item('2-2.2')
def test_eim_2_2_eim_a20_a21_lpddr2_64bit(board):
    """2-2.2: 64-bit LPDDR2 needs EIM_A20/A21 (CFG3[4:5]) in the boot switch matrix. Applies to LPDDR2 only."""
    from test_ddr import dram_kind
    kind = dram_kind(board)
    width = sum(1 for p in board.u1_pins(r'DRAM_D\d+') if not board.is_nc(p.net))
    if kind != 'LPDDR2' or width != 64:
        pytest.skip(f'not-applicable: memory is {kind}, {width}-bit data bus (U2 {board.comps["U2"].value})')


@item('2-2.3')
def test_eim_2_3_boot_lines_not_driven(board):
    """2-2.3: EIM boot lines only as outputs / not loaded so the strap flips; inputs need isolation.
    Checked: no active device pin (any non-passive component pin) sits on a BOOT_CFG net."""
    bad = []
    for bit, p in boot_cfg_pins(board):
        for c, pin in functional_loads(board, p.net):
            if c.kind in ('R', 'C', 'TP'):
                continue
            bad.append(f'BOOT_CFG{bit:02d} ({p.ball}, {board.short(p.net)}) driven/loaded by {c.ref}.{pin}')
    assert not bad, '\n'.join(bad)


# owner decision 2026-11-29: BOOT_CFG18-23 unstrapped (internal pull-down at reset), test points instead
OWNER_UNSTRAPPED = set(range(18, 24))
OWNER_UNREACHABLE = {}   # bit -> reason, for a ball that cannot be escaped (none: TP12-TP14, TP16-TP18)


@item('2-2.4')
def test_eim_2_4_boot_cfg_not_floating(board):
    """2-2.4: with GPIO boot override (BT_FUSE_SEL unprogrammed) every BOOT_CFG signal must be set, not left
    unconnected. Checked: each SRC_BOOT_CFGxx ball has exactly one populated strap direction, or a divider
    that resolves to < 0.2 / > 0.8 VDD. Reports the resulting BOOT_CFG word.
    OWNER DECISION 2026-11-29 (deviation in the yaml): BOOT_CFG18-23 stay unstrapped (internal pull-down at reset);
    each of them must then carry a test point, or be listed in OWNER_UNREACHABLE with the reason."""
    word, bad = {}, []
    for bit, p in boot_cfg_pins(board):
        lvl, why = strap_level(board, p.net)
        word[bit] = lvl
        if lvl not in '01':
            if bit in OWNER_UNSTRAPPED:
                tps = [c.ref for c, _ in board.nodes(p.net) if c.kind == 'TP']
                if tps or bit in OWNER_UNREACHABLE:
                    continue       # owner deviation: internal pull-down at reset, TP (or documented unreachable ball)
                bad.append(f'BOOT_CFG{bit:02d} ball {p.ball}: owner deviation needs a test point (none on '
                           f'{board.describe(p.net)})')
                continue
            bad.append(f'BOOT_CFG{bit:02d} ball {p.ball} net {board.short(p.net)}: {lvl} ({why})')
    s = ''.join({'NC': 'z'}.get(word.get(b, '?'), word.get(b, '?')) for b in range(31, -1, -1))
    assert not bad, f'BOOT_CFG[31:0] = {s} (z = NC, X = undefined)\n' + '\n'.join(bad)


@item('2-3.1')
def test_boot_3_1_boot_mode_pins(board):
    """2-3.1: BOOT_MODE0/1 logic 0 = GND (any R) / direct / NC; logic 1 = VDD_SNVS_IN directly or <= 10 k.
    Checked: every populated pull-up on BOOT_MODEx goes to the VDD_SNVS_IN net and is <= 10 k; pull-downs go
    to GND; no BOOT_MODE pin has populated pull-up and pull-down at once (unless a switch/FET drives it);
    pull-ups to any other rail are an error. Reports the default boot mode."""
    snvs = board.u1_pin('VDD_SNVS_IN').net
    bad, mode = [], {}
    for name in ('SRC_BOOT_MODE0', 'SRC_BOOT_MODE1'):
        p = board.u1_pin(name)
        pulls = board.pulls(p.net)
        for c, rail, d in pulls:
            if d == 'up' and (rail != snvs or (c.val or 0) > 10e3):
                bad.append(f'{name}: pull-up {c} to {rail} (want <= 10 k to VDD_SNVS_IN net {snvs})')
        actives = [c.ref for c, _ in board.nodes(p.net) if c.kind in ('SW', 'Q', 'U') and c.ref != 'U1']
        ups = [c for c, _, d in pulls if d == 'up']
        dns = [c for c, _, d in pulls if d == 'down']
        if ups and dns and not actives:
            bad.append(f'{name}: both pull-up {ups} and pull-down {dns} populated')
        mode[name] = ('1' if ups else '0') + (f' (switchable by {actives})' if actives else '')
    assert not bad, '\n'.join(bad) + f'\nmode: {mode}'
